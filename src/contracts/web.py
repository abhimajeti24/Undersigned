"""The web app: a JSON API, streamed progress for slow work, and the built frontend.

python -m contracts.web
"""

import json
import logging
import mimetypes
import os
import secrets
from collections.abc import Iterator
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

import psycopg
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from contracts import ask, auth, compare, dates, db, model, pdf, review, search
from contracts.chunk import Span, clauses

log = logging.getLogger(__name__)
SITE = Path(__file__).parents[2] / "web" / "dist"
MAX_CONTRACTS = 25
COOKIE, SIGN_IN_COOKIE = "session", "sign_in"

app = FastAPI(title="Contract agent", docs_url=None, redoc_url=None, openapi_url=None)
hosts = os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'wasm-unsafe-eval'; connect-src 'self' blob: data:; worker-src 'self' blob:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


@app.middleware("http")
async def guard(request: Request, call_next):
    # A page on another site can make a browser send our cookie. Browsers say where a request came
    # from in Sec-Fetch-Site, and pages cannot change it.
    origin = request.headers.get("sec-fetch-site", "same-origin")
    if request.method not in ("GET", "HEAD") and origin not in ("same-origin", "none"):
        return JSONResponse({"message": "That request came from another site."}, 403)
    response = await call_next(request)
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    if request.url.path.startswith("/assets/") and response.status_code == 200:
        # The build puts a fingerprint in these names, so a name never changes what it holds.
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    if auth.configured():
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


class Problem(HTTPException):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(status, {"code": code, "message": message})


@app.exception_handler(HTTPException)
def show_problem(_: Request, e: HTTPException) -> JSONResponse:
    detail = e.detail if isinstance(e.detail, dict) else {"code": "error", "message": str(e.detail)}
    return JSONResponse(detail, e.status_code)


@app.exception_handler(pdf.PdfProblem)
def show_pdf_problem(_: Request, e: pdf.PdfProblem) -> JSONResponse:
    return JSONResponse({"code": e.code, "message": e.message}, 422)


@app.exception_handler(model.ModelUnavailable)
def show_model_problem(_: Request, e: model.ModelUnavailable) -> JSONResponse:
    return JSONResponse({"code": e.reason, "message": e.message}, 503)


@app.exception_handler(psycopg.errors.ForeignKeyViolation)
def show_deleted_account(*_) -> JSONResponse:
    """A cookie can outlive its account when the account was deleted from another device."""
    return JSONResponse({"code": "signed_out", "message": "Please sign in."}, 401)


def current_user(request: Request) -> str:
    session = auth.unseal("session", request.cookies.get(COOKIE))
    if not session:
        raise Problem(401, "signed_out", "Please sign in.")
    return session["user"]


User = Annotated[str, Depends(current_user)]


def spend(user: str, text: str, tasks: int = 1) -> None:
    """Longer contracts cost more to read, so they use more of the day's allowance."""
    if not db.take_credit(user, tasks * (1 + len(text) // 50_000)):
        raise Problem(429, "limit", "You have used today's allowance. It resets at midnight UTC.")


# Signing in


def _sign_in(response: Response, user: str) -> Response:
    db.ensure_user(user)
    token = auth.seal("session", auth.SESSION_SECONDS, user=user)
    secure = not auth.dev_login()
    response.set_cookie(
        COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True, secure=secure, samesite="lax"
    )
    return response


@app.get("/auth/login")
def login() -> Response:
    if auth.dev_login():
        return _sign_in(RedirectResponse("/app", 303), auth.DEV_USER)
    if not auth.configured():
        raise Problem(503, "no_sign_in", "Accounts are not open yet. You can still try the sample.")
    url, sealed = auth.begin_sign_in()
    response = RedirectResponse(url, 303)
    response.set_cookie(
        SIGN_IN_COOKIE,
        sealed,
        max_age=auth.SIGN_IN_SECONDS,
        httponly=True,
        secure=True,
        samesite="lax",
    )
    return response


@app.get("/auth/callback")
def callback(request: Request, code: str = "", state: str = "") -> Response:
    try:
        user = auth.finish_sign_in(code, state, request.cookies.get(SIGN_IN_COOKIE))
    except auth.SignInFailed:
        return RedirectResponse("/app?sign_in=failed", 303)
    response = _sign_in(RedirectResponse("/app", 303), user)
    response.delete_cookie(SIGN_IN_COOKIE)
    return response


@app.post("/auth/logout")
def logout() -> Response:
    response = JSONResponse({})
    response.delete_cookie(COOKIE)
    return response


@app.get("/api/me")
def me(request: Request) -> dict:
    session = auth.unseal("session", request.cookies.get(COOKIE))
    return {"signed_in": bool(session), "sign_in_open": auth.dev_login() or auth.configured()}


@app.delete("/api/me")
def delete_account(user: User) -> Response:
    db.delete_user(user)
    _pdf.cache_clear()
    auth.forget(user)
    return logout()


# Contracts


@lru_cache(maxsize=16)
def _pdf(user: str, contract: UUID) -> bytes:
    return db.get_pdf(user, contract)


def find_contract(contract: UUID, user: User) -> dict:
    row = db.get_contract(user, contract)
    if row is None:
        raise Problem(404, "missing", "We could not find that contract.")
    return row


Contract = Annotated[dict, Depends(find_contract)]


def evidence(user: str, contract: dict, span: Span | None) -> dict | None:
    """Everything the page needs to show a quote: its words, its page and where to draw it."""
    if span is None or span[0] is None:
        return None
    pages = [(p[0], p[1]) for p in contract["pages"]]
    sizes = [(p[2], p[3]) for p in contract["pages"]]
    start, end = span
    boxes = pdf.highlight_boxes(
        _pdf(user, contract["id"]), pdf.Document(contract["text"], pages, sizes), start, end
    )
    page = next((i for i, (a, b) in enumerate(pages) if a <= start < b), 0)
    return {
        "start": start,
        "end": end,
        "page": page,
        "text": " ".join(contract["text"][start:end].split()),
        "boxes": [
            [b.page, round(b.x0, 5), round(b.y0, 5), round(b.x1, 5), round(b.y1, 5)] for b in boxes
        ],
    }


def show_review(user: str, contract: dict, row: dict | None) -> dict | None:
    if row is None:
        return None
    findings = [
        {
            **{k: v for k, v in f.items() if k not in ("start", "end")},
            "evidence": evidence(user, contract, (f["start"], f["end"])),
        }
        for f in row["findings"]
    ]
    shown = {
        k: row[k] for k in ("id", "stage", "guess", "kind", "decisions", "problem", "updated_at")
    }
    return {**shown, "options": review.kinds(), "findings": findings}


def show_dates(user: str, contract: dict) -> dict | None:
    timeline = contract["timeline"]
    if timeline is None:
        return None
    known = {a["id"]: a["day"] and date.fromisoformat(a["day"]) for a in timeline["anchors"]}
    anchors = [
        {**a, "key": f"anchor:{i}", "evidence": evidence(user, contract, a["quote"])}
        for i, a in enumerate(timeline["anchors"])
    ]
    rules = [
        {
            **r,
            "key": f"rule:{i}",
            "day": dates.resolve_deadline(r, known),
            "evidence": evidence(user, contract, r["quote"]),
        }
        for i, r in enumerate(timeline["rules"])
    ]
    return {"anchors": anchors, "rules": rules, "keep": timeline.get("keep")}


@app.get("/api/contracts")
def list_contracts(user: User) -> list[dict]:
    return db.list_contracts(user)


@app.post("/api/contracts", status_code=201)
def upload(user: User, file: UploadFile) -> dict:
    if len(db.list_contracts(user)) >= MAX_CONTRACTS:
        message = f"You can keep {MAX_CONTRACTS} contracts. Delete one to add another."
        raise Problem(409, "full", message)
    data = file.file.read(pdf.MAX_BYTES + 1)
    doc = pdf.read_pdf(data)
    spans = clauses(doc.text)
    vectors = search.embed_documents([doc.text[a:b] for a, b in spans])
    return {"id": db.add_contract(user, file.filename or "", data, doc, spans, vectors)}


@app.get("/api/contracts/{contract}")
def open_contract(user: User, contract: Contract) -> dict:
    latest = db.get_review(user, contract=contract["id"])
    return {
        **{k: contract[k] for k in ("id", "name", "kind", "created_at")},
        "pages": [[p[2], p[3]] for p in contract["pages"]],
        "review": show_review(user, contract, latest),
        "dates": show_dates(user, contract),
    }


@app.delete("/api/contracts/{contract}", status_code=204)
def delete_contract(user: User, contract: UUID) -> None:
    if not db.delete_contract(user, contract):
        raise Problem(404, "missing", "We could not find that contract.")
    _pdf.cache_clear()


@app.get("/api/contracts/{contract}/pages/{number}")
def page_image(user: User, contract: Contract, number: int, width: int = 1400) -> Response:
    if not 0 <= number < len(contract["pages"]):
        raise Problem(404, "missing", "There is no such page.")
    image = pdf.render_page(_pdf(user, contract["id"]), number, min(max(width, 200), 2000))
    return Response(
        image, media_type="image/webp", headers={"Cache-Control": "private, max-age=600"}
    )


@app.get("/api/contracts/{contract}/file")
def original_file(user: User, contract: Contract) -> Response:
    """The PDF itself. Page images cannot be read aloud, so this is the accessible copy."""
    headers = {"Content-Disposition": 'inline; filename="contract.pdf"'}
    return Response(_pdf(user, contract["id"]), media_type="application/pdf", headers=headers)


# Slow work, sent as a stream of events so the page can show what is happening


def stream(events: Iterator[dict]) -> StreamingResponse:
    def lines() -> Iterator[str]:
        try:
            for event in events:
                yield f"data: {json.dumps(event, default=str)}\n\n"
        except model.ModelUnavailable as e:
            yield f"data: {json.dumps({'type': 'problem', 'code': e.reason, 'message': e.message})}\n\n"
        except Exception:
            log.exception("a stream failed")
            message = "Something went wrong on our side. Your contract is safe. Please try again."
            yield f"data: {json.dumps({'type': 'problem', 'code': 'error', 'message': message})}\n\n"

    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(lines(), media_type="text/event-stream", headers=headers)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.post("/api/contracts/{contract}/ask")
def ask_question(user: User, contract: Contract, body: Question) -> StreamingResponse:
    spend(user, contract["text"])

    def events() -> Iterator[dict]:
        text, spans = contract["text"], db.get_spans(user, contract["id"])
        graph = ask.build(text, spans, db.finder(user, contract["id"], spans))
        yield {"type": "step", "step": "search"}
        for update in graph.stream({"question": body.question}, stream_mode="updates"):
            ((node, changed),) = update.items()
            if answer := (changed or {}).get("answer"):
                # Only the outcome, never the words, so a rise in withheld answers can be noticed.
                log.info("answer status=%s whole=%s", answer.status, answer.read_everything)
                quotes = [evidence(user, contract, q) for q in answer.quotes]
                yield {"type": "answer", **answer.model_dump(exclude={"quotes"}), "quotes": quotes}
            else:
                yield {"type": "step", "step": node}

    return stream(events())


# Review


def _advance(user: str, contract: dict, row: UUID, value: Any) -> Iterator[dict]:
    """Run the review until it needs the reader again. `value` None carries on after an interruption."""
    text, spans = contract["text"], db.get_spans(user, contract["id"])
    config = {"configurable": {"thread_id": str(row)}}
    # ponytail: holds one database connection while it runs, so DATABASE_CONNECTIONS limits how many
    # reviews can run at once. Move reviews to a queue if that is ever too few.
    with db.as_user(user) as conn:
        if not db.lock_review(conn, row):
            raise Problem(409, "running", "This review is already running in another tab.")
        graph = review.build(lambda _: (text, spans), PostgresSaver(conn))
        for update in graph.stream(value, config, stream_mode="updates"):
            for finding in (update.get("check_group") or {}).get("findings", [])[:1]:
                yield {"type": "group", "group": finding["group"]}
        state = review.status(graph, str(row))
    if state["stage"] == "kind":
        db.update(user, "reviews", row, stage="kind", guess=state["guess"])
    elif state["stage"] == "decisions":
        found = state["findings"]
        failed = all(f["outcome"] == "unchecked" for f in found)
        problem = found[0]["explanation"] if failed else None
        db.update(
            user,
            "reviews",
            row,
            stage="failed" if failed else "decisions",
            findings=found,
            problem=problem,
        )
    elif state["stage"] == "done":
        db.update(user, "reviews", row, stage="done", decisions=state["decisions"])


def find_review(row: UUID, user: User) -> dict:
    found = db.get_review(user, review=row)
    if found is None:
        raise Problem(404, "missing", "We could not find that review.")
    return found


Review = Annotated[dict, Depends(find_review)]


def _reviewed(user: str, contract: dict, row: UUID) -> dict:
    return {
        "type": "review",
        "review": show_review(user, contract, db.get_review(user, review=row)),
    }


@app.post("/api/contracts/{contract}/review")
def start_review(user: User, contract: Contract) -> dict:
    spend(user, contract["text"])
    row = db.add_review(user, contract["id"])
    for _ in _advance(user, contract, row, {"contract_id": str(contract["id"])}):
        pass
    return _reviewed(user, contract, row)["review"]


class Kind(BaseModel):
    kind: str


@app.post("/api/reviews/{row}/kind")
def confirm_kind(user: User, row: Review, body: Kind) -> StreamingResponse:
    if row["stage"] != "kind":
        raise Problem(409, "stage", "This review has already moved on. Reload the page.")
    if body.kind not in review.kinds():
        raise Problem(422, "kind", "We do not have a checklist for that yet.")
    contract = find_contract(row["contract_id"], user)
    groups = review.checklist(body.kind)["groups"]
    spend(user, contract["text"], len(groups))
    db.update(user, "contracts", contract["id"], kind=body.kind)
    db.update(user, "reviews", row["id"], stage="working", kind=body.kind)
    return _run(user, contract, row["id"], Command(resume=body.kind), [g["name"] for g in groups])


@app.post("/api/reviews/{row}/continue")
def continue_review(user: User, row: Review) -> StreamingResponse:
    """Carry on after a closed tab or a crash. Groups that finished are not checked again."""
    if row["stage"] != "working" or not row["kind"]:
        raise Problem(409, "stage", "There is nothing to carry on with. Reload the page.")
    contract = find_contract(row["contract_id"], user)
    groups = [g["name"] for g in review.checklist(row["kind"])["groups"]]
    return _run(user, contract, row["id"], None, groups)


def _run(user: str, contract: dict, row: UUID, value: Any, groups: list[str]) -> StreamingResponse:
    def events() -> Iterator[dict]:
        yield {"type": "groups", "groups": groups}
        try:
            yield from _advance(user, contract, row, value)
        except Problem as e:
            yield {"type": "problem", **e.detail}
            return
        yield _reviewed(user, contract, row)

    return stream(events())


class Decisions(BaseModel):
    decisions: dict[str, bool]


@app.post("/api/reviews/{row}/decisions")
def decide(user: User, row: Review, body: Decisions) -> dict:
    if row["stage"] != "decisions":
        raise Problem(409, "stage", "This review has already been finished. Reload the page.")
    contract = find_contract(row["contract_id"], user)
    for _ in _advance(user, contract, row["id"], Command(resume=body.decisions)):
        pass
    return _reviewed(user, contract, row["id"])["review"]


# Compare


class Pair(BaseModel):
    old: UUID
    new: UUID


def _changes(user: str, pair: Pair) -> tuple[dict, dict, list]:
    if pair.old == pair.new:
        raise Problem(422, "same", "Pick two different contracts.")
    old, new = find_contract(pair.old, user), find_contract(pair.new, user)
    return old, new, compare.diff_clauses(old["text"], new["text"])


@app.post("/api/compare")
def compare_contracts(user: User, pair: Pair) -> dict:
    old, new, changes = _changes(user, pair)
    shown = [
        {
            "kind": c["kind"],
            "pieces": c["pieces"],
            "old": evidence(user, old, c["old"]),
            "new": evidence(user, new, c["new"]),
        }
        for c in changes
    ]
    explanations = db.get_explanations(user, pair.old, pair.new)
    return {"changes": shown, "explanations": explanations}


@app.post("/api/compare/explain")
def explain_changes(user: User, pair: Pair) -> dict:
    old, new, changes = _changes(user, pair)
    spend(user, " ".join(p["text"] for c in changes for p in c["pieces"]))
    kind = new["kind"] or old["kind"]
    reader = review.checklist(kind)["reader"] if kind else "the person signing"
    found = {
        str(i): e.model_dump(exclude={"number"})
        for i, e in compare.explain(changes, reader).items()
    }
    db.save_explanations(user, pair.old, pair.new, found)
    return {"explanations": found}


# Dates


@app.post("/api/contracts/{contract}/dates")
def find_dates(user: User, contract: Contract) -> dict:
    spend(user, contract["text"])
    anchors, rules = dates.extract(contract["text"], db.get_spans(user, contract["id"]))
    timeline = json.loads(json.dumps({"anchors": anchors, "rules": rules}, default=str))
    db.save_dates(user, contract["id"], timeline, [])
    return show_dates(user, {**contract, "timeline": timeline})


class DatesUpdate(BaseModel):
    days: dict[str, date | None]  # the reader's corrections, by anchor id
    keep: list[str] | None = None  # which entries they want, by key. None: not chosen yet


@app.put("/api/contracts/{contract}/dates")
def save_dates(user: User, contract: Contract, body: DatesUpdate) -> dict:
    timeline = contract["timeline"]
    if timeline is None:
        raise Problem(409, "stage", "Find the dates first.")
    for a in timeline["anchors"]:
        if a["id"] in body.days:
            day = body.days[a["id"]]
            a["day"] = day and day.isoformat()
    timeline["keep"] = body.keep
    shown = show_dates(user, {**contract, "timeline": timeline})
    chosen = []
    for item in [*shown["anchors"], *shown["rules"]]:
        if item["key"] in (body.keep or []) and item["day"]:
            quote = item["evidence"]
            chosen.append(
                {
                    "label": item["label"],
                    "day": item["day"],
                    "note": quote["text"] if quote else "",
                    "quote": (quote["start"], quote["end"]) if quote else (None, None),
                }
            )
    db.save_dates(user, contract["id"], timeline, chosen)
    return shown


@app.get("/api/contracts/{contract}/dates.ics")
def calendar_file(user: User, contract: Contract) -> Response:
    rows = db.get_deadlines(user, contract["id"])
    if not rows:
        raise Problem(404, "missing", "Choose at least one date first.")
    headers = {"Content-Disposition": 'attachment; filename="contract-dates.ics"'}
    return Response(
        dates.to_ics(rows, contract["name"]), media_type="text/calendar", headers=headers
    )


# The built frontend. The landing page and the product are separate, so the product stays light.


@app.get("/app")
@app.get("/app/{_:path}")
@app.get("/sample")
def product(_: str = "") -> FileResponse:
    return FileResponse(SITE / "app.html", headers={"Cache-Control": "no-cache"})


@app.api_route("/", methods=["GET", "HEAD"])
def landing() -> HTMLResponse:
    """Chat apps that show a preview of a link need the full address of the picture."""
    page = (SITE / "index.html").read_text(encoding="utf-8")
    here = os.environ.get("PUBLIC_URL", "").rstrip("/")
    page = page.replace('content="/og.jpg"', f'content="{here}/og.jpg"')
    return HTMLResponse(page, headers={"Cache-Control": "no-cache"})


# Windows can call .js "text/plain", and the browser then refuses to run it.
for suffix, kind in {
    ".js": "text/javascript",
    ".webp": "image/webp",
    ".glb": "model/gltf-binary",
}.items():
    mimetypes.add_type(kind, suffix)

if SITE.exists():
    app.mount("/", StaticFiles(directory=SITE, html=True))


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    if not auth.dev_login() and len(os.environ.get("SESSION_SECRET", "")) < 32:
        raise SystemExit(f"Set SESSION_SECRET first. For example: {secrets.token_hex(32)}")
    db.pool()
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host=host, port=port, access_log=False)


if __name__ == "__main__":
    main()
