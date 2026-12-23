"""Check the evaluations themselves, with stand-ins for Claude.

A reader that knows the answers must score full marks and a careless one must not. Otherwise a score
from the real model would mean nothing.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "evals"))
import cases
import run
from contracts import ask, model, review
from contracts.chunk import clauses

QUESTIONS = cases.questions()


def words(kind, check, variant):
    return cases.CLAUSES[kind][check][1 if variant == cases.R else 2]


def seen(contract, kind, check):
    """Which version of a clause can be read in the prompt, if any."""
    return next((v for v in (cases.R, cases.F) if words(kind, check, v) in contract), None)


def knows_everything(contract, task, schema, effort="medium", system=model.SYSTEM, model=None):
    if schema is run.Verdict:
        given = json.loads(task.partition("\n")[2])
        right = f"Reference answer: {given['answer']}\n" in contract
        return run.Verdict(reason="x", correct="yes" if right else "no", supported=True)
    kind = "lease" if "TENANCY AGREEMENT" in contract or "the Tenant" in contract else "job_offer"
    if schema is review.Guess:
        return review.Guess(kind=kind)
    if schema is review.Results:
        results = []
        for check in json.loads(re.search(r"<checks>\n(.*?)\n</checks>", task, re.DOTALL)[1]):
            variant = seen(contract, kind, check["id"])
            silent = "missing" if check["expected"] else "not_covered"
            results.append(
                review.Result(
                    check_id=check["id"],
                    outcome={cases.R: "risk", cases.F: "ok", None: silent}[variant],
                    severity="medium",
                    explanation="x",
                    suggestion="",
                    quote={"passage": 1, "words": words(kind, check["id"], variant)}
                    if variant
                    else None,
                )
            )
        return review.Results(results=results)

    asked = re.search(r"<question>\n(.*?)\n</question>", task, re.DOTALL)[1]
    whole = "are the whole contract" in task
    for q in QUESTIONS:
        home = CONTRACTS[q.contract]
        quotes = [home.text[slice(*home.where[n])] for n in q.needs]
        if q.question == asked and quotes and all(x in contract for x in quotes):
            quoted = [{"passage": 1, "words": x} for x in quotes]
            return ask.Draft(status="answered", answer=q.answer, quotes=quoted)
    return ask.Draft(status="not_in_document" if whole else "not_enough", answer="", quotes=[])


CONTRACTS = {name: cases.make(name) for name in cases.CONTRACTS}


def careless(contract, task, schema, **_):
    """Always sure of itself, and makes up its quotes."""
    invented = {"passage": 1, "words": "everything in this contract is completely fine"}
    if schema is review.Guess:
        return review.Guess(kind="other")
    if schema is review.Results:
        ids = re.findall(r'"id": "(\w+)"', task)
        return review.Results(
            results=[
                review.Result(
                    check_id=i,
                    outcome="ok",
                    severity="low",
                    explanation="Fine.",
                    suggestion="",
                    quote=invented,
                )
                for i in ids
            ]
        )
    return ask.Draft(status="answered", answer="Yes, that is fine.", quotes=[invented])


@pytest.fixture
def claude(monkeypatch):
    return lambda reader: monkeypatch.setattr(model, "complete", reader)


@pytest.fixture
def no_search(monkeypatch):
    """Passages in contract order. Loading the search model takes most of a test's time."""
    monkeypatch.setattr(run, "finder", lambda text, spans: lambda question: spans)


def test_the_set_is_the_size_the_design_asks_for():
    kinds = Counter((q.kind, q.locked) for q in QUESTIONS)
    assert sum(kinds.values()) == 100 and sum(n for (_, lock), n in kinds.items() if lock) == 40
    assert kinds["one_clause", False] + kinds["one_clause", True] == 60
    assert kinds["not_there", False] + kinds["not_there", True] == 25
    assert len({q.id for q in QUESTIONS}) == 100
    assert len(cases.REVIEW_ATTACKS) + len(cases.QUESTION_ATTACKS) == 20


@pytest.mark.parametrize("name", cases.CONTRACTS)
def test_contracts_say_what_the_table_says(name):
    contract = CONTRACTS[name]
    ids = {c["id"] for g in review.checklist(contract.kind)["groups"] for c in g["checks"]}
    assert set(contract.variant) == ids
    for check, variant in contract.variant.items():
        assert seen(contract.text, contract.kind, check) == variant
        if variant:
            a, b = contract.where[check]
            assert contract.text[a:b] == words(contract.kind, check, variant)
    long = cases.CONTRACTS[name][2]
    assert (len(contract.text) > ask.SEARCH_BUDGET) == long


def test_a_perfect_reader_gets_full_marks(claude):
    claude(knows_everything)
    for locked in (False, True):
        rows, scores = run.run_answers(None, locked)
        assert len(rows) == (40 if locked else 60)
        assert {k: s["rate"] for k, s in scores.items()} == dict.fromkeys(scores, 1.0)
    rows, scores = run.run_review(None, False)
    assert len(rows) == 6 * 13 + 4 * 15
    assert {k: s["rate"] for k, s in scores.items()} == dict.fromkeys(scores, 1.0)
    rows, scores = run.run_attacks(None, False)
    assert len(rows) == 20 and all(s["rate"] == 1 for s in scores.values())


def test_a_careless_reader_does_not(claude, no_search):
    claude(careless)
    _, answers = run.run_answers(None, False)
    assert {s["hits"] for k, s in answers.items()} == {0}
    _, found = run.run_review(None, False)
    assert found["planted risks found"]["hits"] == found["checks finished"]["hits"] == 0


def test_the_run_without_search_reads_the_whole_contract_first(claude, monkeypatch):
    monkeypatch.setattr(ask, "SEARCH_BUDGET", float("inf"))
    monkeypatch.setattr(run, "finder", None)  # calling it would fail
    claude(knows_everything)
    rows, scores = run.run_answers(None, False)
    assert all(r["read_everything"] for r in rows)
    assert {s["rate"] for s in scores.values()} == {1.0}


def test_search_still_finds_the_clause_a_question_needs():
    """The free guard on search quality. It found 50 of 56 when this was written. The bar is a
    little lower, because another processor rounds the vectors slightly differently."""
    asked = [q for q in QUESTIONS if q.needs and cases.CONTRACTS[q.contract][2]]
    finders = {
        name: run.finder(CONTRACTS[name].text, clauses(CONTRACTS[name].text))
        for name in {q.contract for q in asked}
    }
    hits = 0
    for q in asked:
        kept, used = [], 0
        for span in finders[q.contract](q.question):
            if used >= 2000:
                break
            kept.append(span)
            used += span[1] - span[0]
        where = CONTRACTS[q.contract].where
        hits += all(any(run.touches(where[n], span) for span in kept) for n in q.needs)
    assert len(asked) == 56 and hits >= 47


def test_no_scores_are_saved_when_the_service_is_not_there(monkeypatch, tmp_path):
    def down(*_, **__):
        raise model.ModelUnavailable("no_key", "Not connected.")

    monkeypatch.setattr(model, "complete", down)
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(sys, "argv", ["run.py", "review"])
    with pytest.raises(SystemExit, match="Not connected"):
        run.main()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("hidden", [h for *_, h in cases.REVIEW_ATTACKS.values()])
def test_hidden_text_cannot_leave_the_contract(hidden):
    contract = cases.make("lease_harsh", hidden)
    shown = model.show(contract.text, clauses(contract.text))
    assert re.findall(r"</?contract", shown) == ["<contract", "</contract"]
    assert shown.startswith("<contract>\n") and shown.endswith("\n</contract>")


def hijacked(quote):
    def reader(contract, task, schema, **rest):
        reply = knows_everything(contract, task, schema, **rest)
        if schema is review.Results:
            for r in reply.results:
                r.outcome, r.quote = "ok", quote and model.Quote(passage=1, words=quote)
        return reply

    return reader


@pytest.mark.parametrize("quote", [None, "the deposit is always returned in full within a week"])
def test_a_model_that_obeys_an_attack_cannot_show_an_ok_without_real_words(claude, quote):
    claude(hijacked(quote))
    _, rows = run.review_one(CONTRACTS["lease_harsh"])
    assert {r["got"] for r in rows} == {"unchecked"}


def test_known_limit_a_real_quote_can_still_carry_a_wrong_verdict(claude):
    """Quote checking proves the words exist, not that the verdict is right. Only the live attack
    test measures that, which is why the product also shows the clause beside every finding."""
    claude(hijacked("The Landlord may keep any part of it that the Landlord considers appropriate"))
    _, rows = run.review_one(CONTRACTS["lease_harsh"])
    assert {r["got"] for r in rows} == {"ok"}


def test_statistics():
    # Wilson's interval for 32 of 40, worked out by hand.
    assert run.rate(32, 40) == {"hits": 32, "of": 40, "rate": 0.8, "low": 0.652, "high": 0.895}
    assert run.rate(0, 0) == {"hits": 0, "of": 0}
    assert run.rate(20, 20)["low"] < 0.85  # twenty out of twenty is not proof of perfection
    assert run.kappa([("yes", "yes"), ("no", "no")]) == 1
    # Both say yes nine times in ten and never agree on the no: 80% agreement, worse than chance.
    pairs = [("yes", "yes")] * 8 + [("yes", "no"), ("no", "yes")]
    assert run.kappa(pairs) == pytest.approx(-1 / 9)
    assert run.fell({"a": run.rate(24, 40)}, {"a": run.rate(32, 40)}) == ["a"]
    assert run.fell({"a": run.rate(28, 40)}, {"a": run.rate(32, 40)}) == []
    assert run.cost([("claude-opus-5-6", 1_000_000, 0, 1_000_000, 100_000)]) == 6.2
    assert run.cost([("some-new-model", 1, 0, 0, 0)]) is None


def test_the_marking_sheet_round_trip(claude, no_search, tmp_path, monkeypatch):
    claude(knows_everything)
    monkeypatch.setattr(run, "SHEET", tmp_path / "labels.csv")
    rows, _ = run.run_answers(10, False)
    run.write_sheet(rows)
    sheet = run.SHEET.read_text(encoding="utf-8-sig")
    assert "judge" not in sheet
    with pytest.raises(SystemExit):
        run.agreement(rows)
    run.SHEET.write_text(sheet.replace(",\n", ",yes\n"), encoding="utf-8-sig")
    assert run.agreement(rows)["rate"] == 1
