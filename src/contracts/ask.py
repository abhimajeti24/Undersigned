"""Answer a question about one contract, or say that the contract does not cover it.

    search --> write --enough--> check quotes --good--> done
                 |                    |
             not enough              bad --> write again, once
                 |
                 v
          read the whole contract --> write

"It doesn't say" is only ever concluded after the whole contract has been read, never from a search
that may have missed something.
"""

from collections.abc import Callable
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from contracts import model
from contracts.chunk import Span

SEARCH_BUDGET = 8000


class Draft(BaseModel):
    status: Literal["answered", "not_enough", "not_in_document"] = Field(
        description="answered: the passages answer the question. not_enough: they do not, but other "
        "parts of the contract might. not_in_document: you have been told this is the whole contract "
        "and it does not say."
    )
    answer: str = Field(description="One to four short sentences. Lead with the direct answer.")
    quotes: list[model.Quote] = Field(description="The words that prove the answer. Empty if none.")


class Answer(BaseModel):
    status: Literal["answered", "not_in_document", "unverified"]
    text: str
    quotes: list[Span] = []
    read_everything: bool = False


class State(TypedDict, total=False):
    question: str
    spans: list[Span]
    whole: bool
    feedback: str
    draft: Draft
    answer: Answer


def build(text: str, everything: list[Span], find: Callable[[str], list[Span]]):
    """`find` returns passages for a question, best first."""

    def search(state: State) -> State:
        chosen, used = [], 0
        for span in find(state["question"]):
            if used >= SEARCH_BUDGET:
                break
            chosen.append(span)
            used += span[1] - span[0]
        # In the order they appear in the contract, which reads better than order of relevance.
        whole = used >= sum(b - a for a, b in everything)
        return {"spans": sorted(chosen), "whole": whole}

    def read_all(state: State) -> State:
        return {"spans": everything, "whole": True, "feedback": ""}

    def write(state: State) -> State:
        scope = (
            "The passages above are the whole contract."
            if state["whole"]
            else "The passages above are only the parts that looked most relevant."
        )
        task = (
            f"{scope}\n\nAnswer the reader's question using only those passages.\n\n"
            f"<question>\n{state['question']}\n</question>\n{state.get('feedback', '')}"
        )
        return {"draft": model.complete(model.show(text, state["spans"]), task, Draft)}

    def after_write(state: State) -> str:
        if state["draft"].status == "answered":
            return "check"
        return "conclude" if state["whole"] else "read_all"

    def check(state: State) -> State:
        draft = state["draft"]
        found = [model.verify(q, text, state["spans"]) for q in draft.quotes]
        if found and all(found):
            answer = Answer(
                status="answered", text=draft.answer, quotes=found, read_everything=state["whole"]
            )
            return {"answer": answer}
        if state.get("feedback"):
            return {
                "answer": Answer(
                    status="unverified",
                    text="We found something but could not match it to exact words in your contract, "
                    "so we are not showing it.",
                    read_everything=state["whole"],
                )
            }
        wrong = [q.words for q, span in zip(draft.quotes, found) if not span]
        return {
            "feedback": "\nYour last attempt could not be used. "
            + (f"These words are not in the contract: {wrong}. " if wrong else "It had no quote. ")
            + "Copy the exact words from one passage."
        }

    def conclude(state: State) -> State:
        text = "This contract doesn't say."
        return {"answer": Answer(status="not_in_document", text=text, read_everything=True)}

    graph = StateGraph(State)
    for node in (search, write, read_all, check, conclude):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "search")
    graph.add_edge("search", "write")
    graph.add_edge("read_all", "write")
    graph.add_conditional_edges("write", after_write, ["check", "conclude", "read_all"])
    graph.add_conditional_edges(
        "check", lambda s: END if s.get("answer") else "write", [END, "write"]
    )
    graph.add_edge("conclude", END)
    return graph.compile()


def answer(
    question: str, text: str, everything: list[Span], find: Callable[[str], list[Span]]
) -> Answer:
    return build(text, everything, find).invoke({"question": question})["answer"]
