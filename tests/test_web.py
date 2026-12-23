"""The web API end to end: real HTTP, real database, stand-in for Claude."""

import io
import json
import mimetypes
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from contracts import ask, auth, compare, dates, model, review

pytestmark = pytest.mark.neon

LEASE = [
    "1. Term",
    "This lease starts on 1 September 2026 and ends on 31 August 2027.",
    "2. Rent",
    "The Tenant shall pay rent of $2,150 on the first day of each month.",
    "3. Deposit",
    "The Landlord may keep any part of the deposit at its sole discretion.",
    "4. Notice",
    "The Tenant must give notice at least 60 days before the end of the term.",
]
DEPOSIT = "keep any part of the deposit at its sole discretion"


def make_pdf(lines=LEASE):
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=A4)
    for i, line in enumerate(lines):
        canvas.drawString(60, 760 - 24 * i, line)
    canvas.showPage()
    canvas.save()
    return out.getvalue()


@pytest.fixture
def client(database, user, monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "x" * 40)
    monkeypatch.setenv("APP_DAILY_LIMIT", "1000000")
    auth._secret.cache_clear()
    from contracts import web

    def make(name=None):
        c = TestClient(web.app, base_url="http://localhost")
        c.cookies.set(web.COOKIE, auth.seal("session", 60, user=name or user()))
        return c

    yield make
    auth._secret.cache_clear()


@pytest.fixture
def claude(monkeypatch):
    """Plays the model. Set `state["fail"]` to a check id to make that group fail."""
    state = {"fail": None, "calls": 0}

    def quote(contract, words):
        passage = next(p for p in contract.split("\n\n[") if words in " ".join(p.split()))
        return {"passage": int(re.search(r"\d+", passage)[0]), "words": words}

    def complete(contract, task, schema, effort="medium"):
        state["calls"] += 1
        if state["fail"] == "all":
            raise model.ModelUnavailable("no_key", "The AI service has not been connected yet.")
        if schema is review.Guess:
            return schema(kind="lease")
        if schema is review.Results:
            checks = json.loads(re.search(r"<checks>\n(.*?)\n</checks>", task, re.DOTALL)[1])
            if state["fail"] in {c["id"] for c in checks}:
                raise RuntimeError("the program stopped here")
            rows = []
            for c in checks:
                risk = c["id"] == "deposit_return"
                row = {
                    "check_id": c["id"],
                    "severity": "high",
                    "explanation": "x",
                    "suggestion": "",
                }
                row |= (
                    {"outcome": "risk", "quote": quote(contract, DEPOSIT)}
                    if risk
                    else {"outcome": "missing", "quote": None}
                )
                rows.append(row)
            return schema.model_validate({"results": rows})
        if schema is ask.Draft:
            words = "pay rent of $2,150 on the first day"
            return schema(status="answered", answer="$2,150.", quotes=[quote(contract, words)])
        if schema is dates.Extracted:
            end = {
                "id": "end",
                "label": "Lease ends",
                "day": "2027-08-31",
                "quote": quote(contract, "ends on 31 August 2027"),
            }
            rule = {
                "label": "Give notice",
                "anchor": "end",
                "direction": "before",
                "amount": 60,
                "unit": "day",
            }
            rule["quote"] = quote(contract, "at least 60 days before the end of the term")
            return schema.model_validate({"anchors": [end], "rules": [rule]})
        assert schema is compare.Explanations
        return schema(items=[{"number": 1, "effect": "worse", "summary": "Rent went up."}])

    monkeypatch.setattr(model, "complete", complete)
    return state


def add(client, lines=LEASE, name="My lease.pdf"):
    reply = client.post(
        "/api/contracts", files={"file": (name, make_pdf(lines), "application/pdf")}
    )
    assert reply.status_code == 201, reply.text
    return reply.json()["id"]


def events(reply):
    assert reply.status_code == 200, reply.text
    return [json.loads(line[6:]) for line in reply.text.splitlines() if line.startswith("data: ")]


def test_upload_open_and_delete(client):
    c = client()
    contract = add(c)
    (row,) = c.get("/api/contracts").json()
    assert (row["name"], row["pages"], row["review"]) == ("My lease", 1, None)
    opened = c.get(f"/api/contracts/{contract}").json()
    assert opened["review"] is None and opened["dates"] is None
    assert [round(v) for v in opened["pages"][0]] == [595, 842]
    image = c.get(f"/api/contracts/{contract}/pages/0?width=300")
    assert image.headers["content-type"] == "image/webp" and image.content[:4] == b"RIFF"
    assert c.get(f"/api/contracts/{contract}/pages/1").status_code == 404
    assert c.delete(f"/api/contracts/{contract}").status_code == 204
    assert c.get(f"/api/contracts/{contract}/pages/0").status_code == 404
    assert c.get("/api/contracts").json() == []


def test_unreadable_files_say_what_to_do(client):
    c = client()
    for data, code in (
        (b"hello", "not_pdf"),
        (make_pdf([]), "scanned"),
        (b"%PDF-" + b"0" * 10_500_000, "too_large"),
    ):
        reply = c.post("/api/contracts", files={"file": ("a.pdf", data)})
        assert reply.status_code == 422 and reply.json()["code"] == code


def test_ask(client, claude, caplog):
    caplog.set_level("INFO", "contracts")
    c = client()
    contract = add(c)
    seen = events(c.post(f"/api/contracts/{contract}/ask", json={"question": "How much is rent?"}))
    assert seen[0] == {"type": "step", "step": "search"}
    answer = seen[-1]
    assert (answer["type"], answer["status"], answer["text"]) == ("answer", "answered", "$2,150.")
    (quote,) = answer["quotes"]
    assert quote["text"] == "pay rent of $2,150 on the first day" and quote["page"] == 0
    page, x0, y0, x1, y1 = quote["boxes"][0]
    assert page == 0 and 0 < x0 < x1 < 1 and 0 < y0 < y1 < 0.3
    assert c.post(f"/api/contracts/{contract}/ask", json={"question": "x" * 501}).status_code == 422
    assert "answer status=answered" in caplog.text  # the outcome is logged
    assert "2,150" not in caplog.text and "How much" not in caplog.text  # the words are not


def test_review_from_start_to_finish(client, claude):
    c = client()
    contract = add(c)
    started = c.post(f"/api/contracts/{contract}/review").json()
    assert (started["stage"], started["guess"]) == ("kind", "lease")
    url = f"/api/reviews/{started['id']}"
    assert c.post(f"{url}/kind", json={"kind": "nonsense"}).status_code == 422
    seen = events(c.post(f"{url}/kind", json={"kind": "lease"}))
    assert len(seen[0]["groups"]) == 4
    assert {e["group"] for e in seen if e["type"] == "group"} == set(seen[0]["groups"])
    done = seen[-1]["review"]
    assert done["stage"] == "decisions" and done["findings"][0]["evidence"]["text"] == DEPOSIT
    assert c.post(f"{url}/kind", json={"kind": "lease"}).status_code == 409
    final = c.post(f"{url}/decisions", json={"decisions": {"deposit_return": True}}).json()
    assert final["stage"] == "done" and final["decisions"] == {"deposit_return": True}
    assert c.get(f"/api/contracts/{contract}").json()["review"] == final
    assert c.get("/api/contracts").json()[0]["kind"] == "lease"


def test_a_review_that_stops_halfway_carries_on(client, claude):
    c = client()
    contract = add(c)
    started = c.post(f"/api/contracts/{contract}/review").json()
    url = f"/api/reviews/{started['id']}"
    claude["fail"] = "repairs"  # one group crashes the run
    seen = events(c.post(f"{url}/kind", json={"kind": "lease"}))
    assert seen[-1]["type"] == "problem" and "stopped here" not in seen[-1]["message"]
    assert c.get(f"/api/contracts/{contract}").json()["review"]["stage"] == "working"
    claude["fail"], before = None, claude["calls"]
    seen = events(c.post(f"{url}/continue"))
    assert seen[-1]["review"]["stage"] == "decisions"
    assert claude["calls"] - before < 4, "groups that had finished were paid for again"


def test_without_an_ai_connection_nothing_breaks(client, claude):
    c = client()
    contract = add(c)
    claude["fail"] = "all"
    seen = events(c.post(f"/api/contracts/{contract}/ask", json={"question": "How much is rent?"}))
    assert (seen[-1]["type"], seen[-1]["code"]) == ("problem", "no_key")
    assert c.post(f"/api/contracts/{contract}/dates").status_code == 503
    started = c.post(f"/api/contracts/{contract}/review").json()
    assert started["guess"] == "other"
    seen = events(c.post(f"/api/reviews/{started['id']}/kind", json={"kind": "lease"}))
    assert seen[-1]["review"]["stage"] == "failed" and "connected" in seen[-1]["review"]["problem"]


def test_compare(client, claude):
    c = client()
    old = add(c)
    new = add(c, [line.replace("$2,150", "$2,400") for line in LEASE], "New.pdf")
    reply = c.post("/api/compare", json={"old": old, "new": new}).json()
    (change,) = reply["changes"]
    assert change["kind"] == "edited" and change["new"]["boxes"] and reply["explanations"] is None
    explained = c.post("/api/compare/explain", json={"old": old, "new": new}).json()["explanations"]
    assert explained == {"0": {"effect": "worse", "summary": "Rent went up."}}
    assert c.post("/api/compare", json={"old": old, "new": new}).json()["explanations"] == explained
    assert c.post("/api/compare", json={"old": old, "new": old}).status_code == 422


def test_dates(client, claude):
    c = client()
    contract = add(c)
    url = f"/api/contracts/{contract}/dates"
    assert c.get(f"{url}.ics").status_code == 404
    found = c.post(url).json()
    assert found["anchors"][0]["day"] == "2027-08-31" and found["rules"][0]["day"] == "2027-07-02"
    saved = c.put(url, json={"days": {"end": "2027-09-30"}, "keep": ["rule:0"]}).json()
    assert saved["rules"][0]["day"] == "2027-08-01"
    calendar = c.get(f"{url}.ics")
    assert (
        "DTSTART;VALUE=DATE:20270801" in calendar.text
        and "attachment" in calendar.headers["content-disposition"]
    )
    assert c.get(f"/api/contracts/{contract}").json()["dates"] == saved
    assert c.get("/api/contracts").json()[0]["next_deadline"] == "2027-08-01"


def test_strangers_are_kept_out_of_every_route(client, claude):
    mine, theirs = client(), client()
    contract = add(mine)
    row = mine.post(f"/api/contracts/{contract}/review").json()["id"]
    own = add(theirs)
    calls = [
        ("GET", f"/api/contracts/{contract}", None),
        ("DELETE", f"/api/contracts/{contract}", None),
        ("GET", f"/api/contracts/{contract}/pages/0", None),
        ("GET", f"/api/contracts/{contract}/file", None),
        ("POST", f"/api/contracts/{contract}/ask", {"question": "How much is rent?"}),
        ("POST", f"/api/contracts/{contract}/review", None),
        ("POST", f"/api/reviews/{row}/kind", {"kind": "lease"}),
        ("POST", f"/api/reviews/{row}/continue", None),
        ("POST", f"/api/reviews/{row}/decisions", {"decisions": {}}),
        ("POST", "/api/compare", {"old": contract, "new": own}),
        ("POST", "/api/compare/explain", {"old": own, "new": contract}),
        ("POST", f"/api/contracts/{contract}/dates", None),
        ("PUT", f"/api/contracts/{contract}/dates", {"days": {}, "keep": []}),
        ("GET", f"/api/contracts/{contract}/dates.ics", None),
    ]
    from contracts import web

    routes = {(m, r.path) for r in web.app.routes for m in getattr(r, "methods", ())}
    private = {(m, p) for m, p in routes if "{" in p and p.startswith("/api") or "compare" in p}
    assert len({m for m in private if m[0] != "HEAD"}) == len(calls), (
        "a new route needs a line above"
    )

    signed_out = TestClient(web.app, base_url="http://localhost")
    for method, url, body in calls:
        assert theirs.request(method, url, json=body).status_code == 404, url
        assert signed_out.request(method, url, json=body).status_code == 401, url
    assert mine.get(f"/api/contracts/{contract}").json()["review"]["stage"] == "kind"


def test_requests_from_other_sites_and_hosts_are_refused(client):
    c = client()
    reply = c.request("DELETE", "/api/me", headers={"Sec-Fetch-Site": "cross-site"})
    assert reply.status_code == 403
    assert c.get("/api/contracts", headers={"Host": "evil.example"}).status_code == 400
    assert "frame-ancestors 'none'" in c.get("/api/me").headers["content-security-policy"]


def test_cookies_cannot_be_forged_or_reused(client):
    from contracts import web

    c = client()
    for bad in (
        "nonsense",
        auth.seal("sign-in", 60, user="someone"),
        auth.seal("session", -5, user="someone"),
        "eyJhbGciOiJub25lIn0.eyJ1c2VyIjoieCIsImF1ZCI6InNlc3Npb24iLCJleHAiOjk5OTk5OTk5OTl9.",
    ):
        c.cookies.clear()
        c.cookies.set(web.COOKIE, bad)
        assert c.get("/api/contracts").status_code == 401


def test_the_allowance_runs_out(client, claude, monkeypatch):
    monkeypatch.setenv("USER_DAILY_LIMIT", "1")
    c = client()
    contract = add(c)
    ask_url, body = f"/api/contracts/{contract}/ask", {"question": "How much is rent?"}
    assert c.post(ask_url, json=body).status_code == 200
    assert c.post(ask_url, json=body).json()["code"] == "limit"


def test_deleting_the_account(client):
    c = client()
    add(c)
    reply = c.delete("/api/me")
    assert (
        'session=""' in reply.headers["set-cookie"] and "Max-Age=0" in reply.headers["set-cookie"]
    )
    # The same cookie on another device still has a valid signature, but there is no account behind it.
    assert c.get("/api/contracts").json() == []
    late = c.post("/api/contracts", files={"file": ("a.pdf", make_pdf())})
    assert late.status_code == 401 and late.json()["code"] == "signed_out"


@pytest.mark.parametrize(
    "name, value", [("HOST", "0.0.0.0"), ("PUBLIC_URL", "https://x.example"), ("K_SERVICE", "x")]
)
def test_easy_sign_in_refuses_to_run_in_public(monkeypatch, name, value):
    monkeypatch.setenv("DEV_LOGIN", "1")
    for key in ("HOST", "PUBLIC_URL", "K_SERVICE"):
        monkeypatch.delenv(key, raising=False)
    assert auth.dev_login()
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError):
        auth.dev_login()
    assert os.environ["DEV_LOGIN"] == "1"


def test_scripts_have_a_type_the_browser_will_run():
    from contracts import web  # noqa: F401

    assert mimetypes.guess_type("app.js")[0] == "text/javascript"


def test_link_previews_get_the_full_address_of_the_picture(client, monkeypatch, tmp_path):
    from contracts import web

    page = (Path(__file__).parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    monkeypatch.setattr(web, "SITE", tmp_path)
    monkeypatch.setenv("PUBLIC_URL", "https://contracts.example/")
    c = client()
    assert 'property="og:image" content="https://contracts.example/og.jpg"' in c.get("/").text
    assert c.head("/").status_code == 200
