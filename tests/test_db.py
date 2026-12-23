"""Storage rules, checked against a real Neon database."""

import os
import uuid

import numpy as np
import psycopg
import pytest
from langgraph.checkpoint.postgres import PostgresSaver

from contracts import model, review, search
from contracts.chunk import clauses
from contracts.pdf import Document

pytestmark = pytest.mark.neon

TEXT = "1. Rent\nRent is 2,150 dollars a month.\n2. Pets\nNo cats or dogs are allowed in the flat."
SPANS = clauses(TEXT, min_chars=0)
TABLES = [
    "users",
    "contracts",
    "chunks",
    "reviews",
    "deadlines",
    "comparisons",
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
]


@pytest.fixture
def filled(database, user, monkeypatch):
    """A user with one row or more in every table, including saved agent state."""
    monkeypatch.setattr(
        model, "complete", lambda c, t, schema, effort="medium": review.Guess(kind="lease")
    )

    def fill():
        me = user()
        vectors = np.eye(len(SPANS), search.DIMENSIONS, dtype=np.float32)
        doc = Document(TEXT, [(0, len(TEXT))], [(612, 792)])
        contract = database.add_contract(me, "lease.pdf", b"%PDF-", doc, SPANS, vectors)
        with database.as_user(me) as conn:
            run = conn.execute(
                "insert into reviews (contract_id) values (%s) returning id", [contract]
            )
            run = run.fetchone()["id"]
            conn.execute(
                "insert into deadlines (contract_id, label, day) values (%s, 'Leave', '2030-01-01')",
                [contract],
            )
            conn.execute("insert into comparisons values (%s, %s, '{}')", [contract, contract])
            graph = review.build(lambda _: (TEXT, SPANS), PostgresSaver(conn))
            assert review.start(graph, str(run), str(contract))["stage"] == "kind"
        return me, contract, run

    return fill


def counts(database, user):
    with database.as_user(user) as conn:
        return {t: conn.execute(f"select count(*) as n from {t}").fetchone()["n"] for t in TABLES}


def test_the_app_cannot_skip_the_rules(database, user):
    with database.as_user(user()) as conn:
        me = conn.execute(
            "select current_user as me, rolsuper, rolbypassrls from pg_roles where rolname = current_user"
        ).fetchone()
        assert me == {"me": database.APP_ROLE, "rolsuper": False, "rolbypassrls": False}
        unprotected = conn.execute(
            """select relname from pg_class where relnamespace = 'public'::regnamespace and relkind = 'r'
               and not relrowsecurity and has_table_privilege(oid, 'select')"""
        ).fetchall()
        assert [r["relname"] for r in unprotected] == ["checkpoint_migrations"]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("select * from usage")


def test_another_user_can_reach_nothing(database, user, filled):
    me, contract, run = filled()
    before = counts(database, me)
    assert all(before.values()), before
    other = user()
    assert counts(database, other) == {t: int(t == "users") for t in TABLES}
    assert database.get_contract(other, contract) is None
    assert database.get_pdf(other, contract) is None
    assert database.get_spans(other, contract) == []
    assert database.delete_contract(other, contract) is False
    database.update(other, "contracts", contract, name="stolen")
    with database.as_user(other) as conn:
        assert PostgresSaver(conn).get_tuple({"configurable": {"thread_id": str(run)}}) is None
        for statement in (
            "delete from chunks",
            "update reviews set stage = 'done'",
            "delete from checkpoints",
            "delete from users where id <> current_setting('app.user')",
        ):
            assert conn.execute(statement).rowcount == 0
        for statement, values in (
            (
                "insert into contracts (owner, name, text, pages, pdf) values (%s, 'x', '', '[]', '')",
                [me],
            ),
            (
                "insert into deadlines (contract_id, label, day) values (%s, 'x', '2030-01-01')",
                [contract],
            ),
            ("insert into reviews (contract_id) values (%s)", [contract]),
            (
                "insert into checkpoints (thread_id, checkpoint_id, checkpoint) values (%s, 'x', '{}')",
                [str(run)],
            ),
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement, values)
    assert counts(database, me) == before
    assert database.get_contract(me, contract)["name"] == "lease"


def test_no_user_means_no_rows(database, filled):
    filled()
    with database.pool().connection() as conn:  # as if a caller forgot to say who is asking
        for t in TABLES:
            assert conn.execute(f"select count(*) as n from {t}").fetchone()["n"] == 0
        assert not conn.execute("select take_credit(1, 9, 9) as ok").fetchone()["ok"]
    with pytest.raises(ValueError), database.as_user(""):
        pass


def test_the_user_does_not_stay_on_a_returned_connection(database, user):
    with database.as_user(user()) as conn:
        backend = conn.info.backend_pid
    for _ in range(12):
        with database.pool().connection() as conn:
            assert not conn.execute("select current_setting('app.user', true) as u").fetchone()["u"]
            if conn.info.backend_pid == backend:
                return
    pytest.fail("the connection was thrown away instead of being reused")


def test_deleting_a_contract_leaves_nothing(database, filled):
    me, contract, _ = filled()
    assert database.delete_contract(me, contract)
    assert counts(database, me) == {t: int(t == "users") for t in TABLES}


def test_nothing_is_left_behind_out_of_sight(database, filled):
    """Counted by the owner, who sees rows the app would be shown as missing."""
    import os

    if "TEST_OWNER_DATABASE_URL" not in os.environ:
        pytest.skip("needs TEST_OWNER_DATABASE_URL")
    me, contract, run = filled()
    database.delete_user(me)
    with psycopg.connect(os.environ["TEST_OWNER_DATABASE_URL"]) as conn:
        for t in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            left = conn.execute(
                f"select count(*) from {t} where thread_id = %s", [str(run)]
            ).fetchone()
            assert left == (0,), t
        for t in ("chunks", "reviews", "deadlines"):
            assert conn.execute(
                f"select count(*) from {t} where contract_id = %s", [contract]
            ).fetchone() == (0,)


def test_the_daily_limit(database, user, monkeypatch):
    monkeypatch.setenv("USER_DAILY_LIMIT", "3")
    monkeypatch.setenv("APP_DAILY_LIMIT", "1000000")
    me, other = user(), user()
    assert [
        database.take_credit(me, 2),
        database.take_credit(me, 2),
        database.take_credit(me, 1),
    ] == [True, False, True]
    assert not database.take_credit(me, 1)
    assert database.take_credit(other, 1)
    monkeypatch.setenv("APP_DAILY_LIMIT", "0")
    assert not database.take_credit(other, 1)
    assert not database.take_credit(other, -5)


def test_search_finds_a_clause_by_meaning(database, user):
    me = user()
    vectors = search.embed_documents([TEXT[a:b] for a, b in SPANS])
    contract = database.add_contract(
        me, "lease.pdf", b"%PDF-", Document(TEXT, [(0, len(TEXT))], [(612, 792)]), SPANS, vectors
    )
    find = database.finder(me, contract, SPANS)
    a, b = find("Can I keep an animal?")[0]
    assert "cats" in TEXT[a:b]
    assert database.finder(f"no-{uuid.uuid4()}", contract, SPANS)("zzz") == []


@pytest.mark.parametrize(
    "given, kept",
    [
        ("C:\\Users\\me\\My lease.PDF", "My lease"),
        ("../../x.pdf", "x"),
        (".pdf", "Contract"),
        ("a\x00b\n.pdf", "ab"),
    ],
)
def test_names_are_cleaned(database, given, kept):
    assert database.clean_name(given) == kept


def test_running_the_migrations_again_keeps_the_app_connected(database):
    if "TEST_OWNER_DATABASE_URL" not in os.environ:
        pytest.skip("needs TEST_OWNER_DATABASE_URL")
    assert database.migrate(os.environ["TEST_OWNER_DATABASE_URL"]) is None
    with psycopg.connect(os.environ["TEST_DATABASE_URL"]) as conn:
        assert conn.execute("select current_user").fetchone() == (database.APP_ROLE,)
