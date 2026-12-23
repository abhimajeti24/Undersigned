"""Storage. Every query runs as one user, and the database itself hides everyone else's rows."""

import os
import re
import secrets
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit
from uuid import UUID

import numpy as np
import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from pgvector.psycopg import register_vector
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from contracts import search
from contracts.chunk import Span
from contracts.pdf import Document

MIGRATIONS = Path(__file__).parents[2] / "migrations"
APP_ROLE = "contract_app"
DEPTH = 40  # the most passages one search returns


def migrate(owner_url: str, new_password: bool = False) -> str | None:
    """Bring the schema up to date as the owner.

    Returns the app's connection address when its password was set: the first time, or on request.
    Otherwise the password stays, because a running website is using it.
    """
    password = secrets.token_urlsafe(32)
    with psycopg.connect(owner_url, autocommit=True, row_factory=dict_row) as conn:
        PostgresSaver(conn).setup()
        role = sql.Identifier(APP_ROLE)
        if not conn.execute("select 1 from pg_roles where rolname = %s", [APP_ROLE]).fetchone():
            conn.execute(sql.SQL("create role {} login").format(role))
            new_password = True
        if new_password:
            conn.execute(sql.SQL("alter role {} password {}").format(role, sql.Literal(password)))
        conn.execute("create table if not exists applied_migrations (name text primary key)")
        done = {r["name"] for r in conn.execute("select name from applied_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name not in done:
                with conn.transaction():
                    conn.execute(path.read_text(encoding="utf-8"))
                    conn.execute("insert into applied_migrations values (%s)", [path.name])
    if not new_password:
        return None
    parts = urlsplit(owner_url)
    host = parts.netloc.rsplit("@", 1)[1]
    return urlunsplit(parts._replace(netloc=f"{APP_ROLE}:{quote(password)}@{host}"))


def _clean(conn: psycopg.Connection) -> None:
    conn.execute("select set_config('app.user', '', false), pg_advisory_unlock_all()")


@lru_cache(maxsize=1)
def pool() -> ConnectionPool:
    url = os.environ["DATABASE_URL"]
    if "-pooler." in url:
        # Neon's pooler hands a session to many clients, so one user's setting could reach another.
        raise RuntimeError("DATABASE_URL must be Neon's direct address, without -pooler.")
    return ConnectionPool(
        url,
        min_size=1,
        max_size=int(os.environ.get("DATABASE_CONNECTIONS", "10")),
        kwargs={"autocommit": True, "row_factory": dict_row},
        configure=register_vector,
        reset=_clean,
        check=ConnectionPool.check_connection,  # Neon closes idle connections when it sleeps
        open=True,
    )


@contextmanager
def as_user(user: str) -> Iterator[psycopg.Connection]:
    if not user:
        raise ValueError("A user is required")
    with pool().connection() as conn:
        conn.execute("select set_config('app.user', %s, false)", [user])
        yield conn


def ensure_user(user: str) -> None:
    with as_user(user) as conn:
        conn.execute("insert into users (id) values (%s) on conflict do nothing", [user])


def take_credit(user: str, amount: int) -> bool:
    limits = (
        int(os.environ.get("USER_DAILY_LIMIT", "60")),
        int(os.environ.get("APP_DAILY_LIMIT", "600")),
    )
    with as_user(user) as conn:
        row = conn.execute("select take_credit(%s, %s, %s) as ok", [amount, *limits]).fetchone()
        return row["ok"]


def clean_name(name: str) -> str:
    name = re.sub(r"[\x00-\x1f\x7f]", "", name.replace("\\", "/").rsplit("/", 1)[-1]).strip()
    return re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE)[:200] or "Contract"


def add_contract(
    user: str, name: str, pdf: bytes, doc: Document, spans: Sequence[Span], vectors: np.ndarray
) -> UUID:
    with as_user(user) as conn, conn.transaction():
        row = conn.execute(
            "insert into contracts (owner, name, text, pages, pdf) values (%s, %s, %s, %s, %s) returning id",
            [
                user,
                clean_name(name),
                doc.text,
                Jsonb([[*span, *size] for span, size in zip(doc.pages, doc.sizes, strict=True)]),
                pdf,
            ],
        ).fetchone()
        # COPY would be quicker, but Postgres does not allow it on tables with row-level security.
        conn.cursor().executemany(
            "insert into chunks (contract_id, n, start_at, end_at, embedding) values (%s, %s, %s, %s, %s)",
            [
                (row["id"], n, start, end, vector)
                for n, ((start, end), vector) in enumerate(zip(spans, vectors, strict=True))
            ],
        )
        return row["id"]


def list_contracts(user: str) -> list[dict]:
    with as_user(user) as conn:
        return conn.execute(
            """select c.id, c.name, c.kind, c.created_at, jsonb_array_length(c.pages) as pages,
                      r.stage as review, count(d.id) as deadlines, min(d.day) filter
                          (where d.day >= current_date) as next_deadline
               from contracts c
               left join lateral (select stage from reviews where contract_id = c.id
                                  order by created_at desc limit 1) r on true
               left join deadlines d on d.contract_id = c.id
               group by c.id, r.stage order by c.created_at desc"""
        ).fetchall()


def get_contract(user: str, contract: UUID) -> dict | None:
    """Everything but the PDF."""
    with as_user(user) as conn:
        return conn.execute(
            "select id, name, kind, text, pages, timeline, created_at from contracts where id = %s",
            [contract],
        ).fetchone()


def get_pdf(user: str, contract: UUID) -> bytes | None:
    with as_user(user) as conn:
        row = conn.execute("select pdf from contracts where id = %s", [contract]).fetchone()
        return row and row["pdf"]


def get_spans(user: str, contract: UUID) -> list[Span]:
    with as_user(user) as conn:
        rows = conn.execute(
            "select start_at, end_at from chunks where contract_id = %s order by n", [contract]
        )
        return [(r["start_at"], r["end_at"]) for r in rows]


def owns(user: str, contract: UUID) -> bool:
    with as_user(user) as conn:
        return bool(conn.execute("select 1 from contracts where id = %s", [contract]).fetchone())


def get_review(
    user: str, *, contract: UUID | None = None, review: UUID | None = None
) -> dict | None:
    """The latest review of a contract, or one review by id."""
    with as_user(user) as conn:
        return conn.execute(
            """select * from reviews where contract_id = %s or id = %s
               order by created_at desc limit 1""",
            [contract, review],
        ).fetchone()


def add_review(user: str, contract: UUID) -> UUID:
    with as_user(user) as conn:
        row = conn.execute("insert into reviews (contract_id) values (%s) returning id", [contract])
        return row.fetchone()["id"]


def lock_review(conn: psycopg.Connection, review: UUID) -> bool:
    """Stops two browser tabs from running one review at once. Released with the connection."""
    query = "select pg_try_advisory_lock(hashtextextended(%s, 0)) as ok"
    return conn.execute(query, [str(review)]).fetchone()["ok"]


def get_deadlines(user: str, contract: UUID) -> list[dict]:
    with as_user(user) as conn:
        return conn.execute(
            "select label, day, note, start_at, end_at from deadlines where contract_id = %s order by day, label",
            [contract],
        ).fetchall()


def save_dates(user: str, contract: UUID, timeline: dict, deadlines: Sequence[dict]) -> None:
    with as_user(user) as conn, conn.transaction():
        conn.execute(
            "update contracts set timeline = %s where id = %s", [Jsonb(timeline), contract]
        )
        conn.execute("delete from deadlines where contract_id = %s", [contract])
        conn.cursor().executemany(
            """insert into deadlines (contract_id, label, day, note, start_at, end_at)
               values (%s, %s, %s, %s, %s, %s)""",
            [(contract, d["label"], d["day"], d["note"], *d["quote"]) for d in deadlines],
        )


def get_explanations(user: str, old: UUID, new: UUID) -> dict | None:
    with as_user(user) as conn:
        query = "select explanations from comparisons where old_id = %s and new_id = %s"
        row = conn.execute(query, [old, new]).fetchone()
        return row and row["explanations"]


def save_explanations(user: str, old: UUID, new: UUID, explanations: dict) -> None:
    with as_user(user) as conn:
        conn.execute(
            """insert into comparisons values (%s, %s, %s)
               on conflict (old_id, new_id) do update set explanations = excluded.explanations""",
            [old, new, Jsonb(explanations)],
        )


def delete_contract(user: str, contract: UUID) -> bool:
    """Removes it everywhere. Foreign keys and a trigger do the rest, including saved agent state."""
    with as_user(user) as conn:
        return conn.execute("delete from contracts where id = %s", [contract]).rowcount == 1


def delete_user(user: str) -> None:
    with as_user(user) as conn:
        conn.execute("delete from users where id = %s", [user])


def update(user: str, table: str, row: UUID, **values: Any) -> None:
    """Set columns on one row. Table and column names come from our code, never from a request."""
    pairs = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in values)
    query = sql.SQL("update {} set {} where id = %s").format(sql.Identifier(table), pairs)
    params = [Jsonb(v) if isinstance(v, (dict, list)) else v for v in values.values()]
    with as_user(user) as conn:
        conn.execute(query, [*params, row])


def finder(user: str, contract: UUID, spans: Sequence[Span]) -> Callable[[str], list[Span]]:
    """Search one contract by meaning, closest passages first."""

    def find(question: str) -> list[Span]:
        vector = search.embed_query(question)
        with as_user(user) as conn:
            rows = conn.execute(
                "select n from chunks where contract_id = %s order by embedding <#> %s limit %s",
                [contract, vector, DEPTH],
            ).fetchall()
        return [spans[r["n"]] for r in rows]

    return find


if __name__ == "__main__":  # python -m contracts.db  prints the app's DATABASE_URL the first time
    print(
        migrate(os.environ["OWNER_DATABASE_URL"], "--new-password" in sys.argv)
        or "The tables are up to date. The app keeps its password. For a new one: --new-password"
    )
