"""Work through a checklist for one contract, pausing twice for the reader.

    guess type --> [reader confirms] --> one step per checklist group, in parallel
                                                        |
                         save <-- [reader keeps or dismisses] <-- gather

Progress is saved after every step, so a review survives a restart and can wait for days. The saved
state holds ids, findings and positions. The contract text stays in its own table and is loaded when
needed, so deleting a contract has fewer places to reach.
"""

import json
import logging
import operator
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt
from pydantic import BaseModel, Field

from contracts import model
from contracts.chunk import Span

log = logging.getLogger(__name__)
CHECKLISTS = Path(__file__).parents[2] / "checklists"
ORDER = {"risk": 0, "missing": 1, "unchecked": 2, "ok": 3, "not_covered": 4}
SEVERITY = {"high": 0, "medium": 1, "low": 2}

Load = Callable[[str], tuple[str, list[Span]]]


@lru_cache
def checklist(kind: str) -> dict:
    if kind not in kinds():
        raise ValueError(f"No checklist called {kind!r}")
    return json.loads((CHECKLISTS / f"{kind}.json").read_text(encoding="utf-8"))


@lru_cache
def kinds() -> dict[str, str]:
    files = sorted(CHECKLISTS.glob("*.json"), reverse=True)
    return {p.stem: json.loads(p.read_text(encoding="utf-8"))["name"] for p in files}


class Guess(BaseModel):
    kind: Literal["lease", "job_offer", "other"]


class Result(BaseModel):
    check_id: str
    outcome: Literal["risk", "missing", "ok", "not_covered"] = Field(
        description="risk: a clause matches the concern. missing: the contract is silent and that "
        "matters to the reader. ok: covered and reasonable. not_covered: silent, and that is normal."
    )
    severity: Literal["high", "medium", "low"] = Field(
        description="How much this could cost the reader in money, time or freedom."
    )
    explanation: str = Field(
        description="One to three short sentences on what it means for the reader."
    )
    suggestion: str = Field(
        description="One question or change to raise before signing. Empty if none."
    )
    quote: model.Quote | None = Field(description="Required for risk and ok. Null otherwise.")


class Results(BaseModel):
    results: list[Result]


class Finding(TypedDict):
    check_id: str
    title: str
    group: str
    outcome: Literal["risk", "missing", "ok", "not_covered", "unchecked"]
    severity: str
    explanation: str
    suggestion: str
    start: int | None
    end: int | None


class State(TypedDict, total=False):
    contract_id: str
    guess: str
    kind: str
    findings: Annotated[list[Finding], operator.add]
    ordered: list[Finding]
    decisions: dict[str, bool]


class GroupState(TypedDict):
    contract_id: str
    kind: str
    group: dict


def _finding(check: dict, group: dict, **values) -> Finding:
    blank = {"severity": "low", "suggestion": "", "start": None, "end": None}
    return Finding(
        check_id=check["id"], title=check["title"], group=group["name"], **{**blank, **values}
    )


def build(load: Load, checkpointer=None):
    def guess_type(state: State) -> State:
        text, spans = load(state["contract_id"])
        opening = [s for s in spans if s[0] < 6000]
        task = "What kind of contract is this? Judge by its content. If neither fits, say other."
        try:
            return {
                "guess": model.complete(model.show(text, opening), task, Guess, effort="low").kind
            }
        except model.ModelUnavailable:
            return {"guess": "other"}  # the reader chooses anyway, so this need not stop the review

    def confirm_type(state: State) -> State:
        kind = interrupt({"ask": "kind", "guess": state["guess"], "options": kinds()})
        checklist(kind)  # refuses anything that is not a checklist we have
        return {"kind": kind}

    def groups(state: State) -> list[Send]:
        return [
            Send(
                "check_group",
                {"contract_id": state["contract_id"], "kind": state["kind"], "group": g},
            )
            for g in checklist(state["kind"])["groups"]
        ]

    def check_group(state: GroupState) -> State:
        text, spans = load(state["contract_id"])
        group, contract = state["group"], model.show(text, spans)
        waiting = {c["id"]: c for c in group["checks"]}
        done: list[Finding] = []
        note, problem = (
            "",
            "We could not confirm this one. Please read the contract for it yourself.",
        )
        for _ in range(2):  # the second round only repeats checks that were skipped or misquoted
            checks = [
                {k: c[k] for k in ("id", "title", "look_for", "risky_if", "expected")}
                for c in waiting.values()
            ]
            task = (
                f"This is the whole contract. Work through every check below for "
                f"{checklist(state['kind'])['reader']}. Give exactly one result per check, using its id. "
                f"When `expected` is true and the contract is silent, that is missing.\n\n"
                f"<checks>\n{json.dumps(checks, indent=1)}\n</checks>\n{note}"
            )
            try:
                results = model.complete(contract, task, Results).results
            except model.ModelUnavailable as e:
                log.warning("group %s not checked: %s", group["id"], e.reason)
                problem = e.message
                break
            for r in results:
                if r.check_id not in waiting:
                    continue
                span = model.verify(r.quote, text, spans)
                if r.outcome in ("risk", "ok") and span is None:
                    continue  # a claim about the contract with no real words behind it is not shown
                keep = r.outcome in ("risk", "ok")
                done.append(
                    _finding(
                        waiting.pop(r.check_id),
                        group,
                        outcome=r.outcome,
                        severity=r.severity,
                        explanation=r.explanation,
                        suggestion=r.suggestion,
                        start=span[0] if keep else None,
                        end=span[1] if keep else None,
                    )
                )
            if not waiting:
                break
            note = "\nThese were skipped or their quote was not in the contract. Copy exact words."
        done += [
            _finding(c, group, outcome="unchecked", explanation=problem) for c in waiting.values()
        ]
        return {"findings": done}

    def gather(state: State) -> State:
        def rank(f: Finding):
            return ORDER[f["outcome"]], SEVERITY[f["severity"]], f["start"] or 0

        return {"ordered": sorted(state["findings"], key=rank)}

    def decide(state: State) -> State:
        decisions = interrupt({"ask": "decisions", "findings": state["ordered"]})
        known = {f["check_id"] for f in state["ordered"]}
        return {"decisions": {k: bool(v) for k, v in decisions.items() if k in known}}

    graph = StateGraph(State)
    for node in (guess_type, confirm_type, check_group, gather, decide):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "guess_type")
    graph.add_edge("guess_type", "confirm_type")
    graph.add_conditional_edges("confirm_type", groups, ["check_group"])
    graph.add_edge("check_group", "gather")
    graph.add_edge("gather", "decide")
    graph.add_edge("decide", END)
    return graph.compile(checkpointer=checkpointer)


def _config(review_id: str) -> dict:
    return {"configurable": {"thread_id": review_id}}


def start(graph, review_id: str, contract_id: str) -> dict:
    graph.invoke({"contract_id": contract_id}, _config(review_id))
    return status(graph, review_id)


def resume(graph, review_id: str, value) -> dict:
    graph.invoke(Command(resume=value), _config(review_id))
    return status(graph, review_id)


def status(graph, review_id: str) -> dict:
    """What the reader should see now: a question waiting for them, or the finished review."""
    snapshot = graph.get_state(_config(review_id))
    waiting = [i.value for i in snapshot.interrupts]
    if waiting:
        return {"stage": waiting[0]["ask"], **{k: v for k, v in waiting[0].items() if k != "ask"}}
    if snapshot.next or not snapshot.values:
        return {"stage": "working"}
    values = snapshot.values
    return {"stage": "done", "findings": values["ordered"], "decisions": values["decisions"]}
