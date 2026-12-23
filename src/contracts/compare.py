"""Find what changed between two versions of a contract.

Ordinary code finds every difference, so none can be overlooked. The model only explains them, and
the differences are still shown when no model is available.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from difflib import SequenceMatcher
from itertools import pairwise
from typing import Literal, TypedDict

from pydantic import BaseModel, Field

from contracts import model
from contracts.chunk import Span, clauses

LONG = 2000  # a clause longer than this is compared sentence by sentence
SIMILAR = 0.5  # how many words two clauses must share to count as one clause that was edited
SAME_NUMBER = 0.2  # enough when both carry the same clause number, because rewrites keep the number
PER_CALL = 25

_NUMBER = re.compile(
    r"^\s*(?:(?:article|section|clause)\s+)?(?:\d{1,3}(?:\.\d{1,3})*[.)]?|\([a-z]{1,4}\))\s+",
    re.IGNORECASE,
)
_QUOTES = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"}
)


class Piece(TypedDict):
    op: Literal["same", "added", "removed"]
    text: str


class Change(TypedDict):
    kind: Literal["edited", "added", "removed", "moved"]
    old: Span | None
    new: Span | None
    pieces: list[Piece]


def _units(text: str) -> list[Span]:
    units: list[Span] = []
    for start, end in clauses(text, max_chars=len(text) + 1, min_chars=0):
        if end - start <= LONG:
            units.append((start, end))
            continue
        cuts = [start + m.end() for m in re.finditer(r"[.;:]\s+", text[start:end])]
        edges = sorted({start, *cuts, end})
        units += pairwise(edges)
    return [(a, b) for a, b in units if text[a:b].strip()]


def _key(text: str) -> str:
    """What a clause says, leaving out its number and layout. Renumbering alone is not a change."""
    return " ".join(_NUMBER.sub("", text.translate(_QUOTES)).split())


def _number(text: str) -> str:
    found = _NUMBER.match(text)
    return found.group().strip(" .)(").lower() if found else ""


def _pieces(old: str, new: str) -> list[Piece]:
    a, b = old.split(), new.split()
    pieces: list[Piece] = []
    for op, a1, a2, b1, b2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            pieces.append(Piece(op="same", text=" ".join(b[b1:b2])))
            continue
        if a2 > a1:
            pieces.append(Piece(op="removed", text=" ".join(a[a1:a2])))
        if b2 > b1:
            pieces.append(Piece(op="added", text=" ".join(b[b1:b2])))
    return pieces


def _shared(a: Counter, b: Counter) -> float:
    return 2 * (a & b).total() / ((a.total() + b.total()) or 1)


def diff_clauses(old: str, new: str) -> list[Change]:
    """Every difference, in the order of the new version."""
    olds, news = _units(old), _units(new)
    old_keys = [_key(old[a:b]) for a, b in olds]
    new_keys = [_key(new[a:b]) for a, b in news]

    pairs: dict[int, int] = {}  # new clause -> old clause
    moved: set[int] = set()
    matcher = SequenceMatcher(None, old_keys, new_keys, autojunk=False)
    for block in matcher.get_matching_blocks():
        pairs.update({block.b + i: block.a + i for i in range(block.size)})

    # Same words in a different place.
    waiting = defaultdict(list)
    for i in sorted(set(range(len(olds))) - set(pairs.values()), reverse=True):
        waiting[old_keys[i]].append(i)
    for j, key in enumerate(new_keys):
        if j not in pairs and waiting[key]:
            pairs[j] = waiting[key].pop()
            moved.add(j)

    # What is left is new, gone or edited. The most alike are paired first.
    left_old = sorted(set(range(len(olds))) - set(pairs.values()))
    left_new = [j for j in range(len(news)) if j not in pairs]
    words_old = {i: Counter(old_keys[i].lower().split()) for i in left_old}
    words_new = {j: Counter(new_keys[j].lower().split()) for j in left_new}
    number_old = {i: _number(old[slice(*olds[i])]) for i in left_old}
    number_new = {j: _number(new[slice(*news[j])]) for j in left_new}
    # ponytail: compares every leftover pair, fine for hundreds of clauses, not for thousands
    scored = [
        (_shared(words_old[i], words_new[j]), -abs(i - j), i, j) for i in left_old for j in left_new
    ]
    used: set[int] = set()
    edited: set[int] = set()
    for score, _, i, j in sorted(scored, reverse=True):
        rewritten = number_old[i] and number_old[i] == number_new[j] and score >= SAME_NUMBER
        if (score >= SIMILAR or rewritten) and i not in used and j not in pairs:
            pairs[j] = i
            used.add(i)
            edited.add(j)

    placed: list[tuple[float, Change]] = []
    for j, span in enumerate(news):
        if j not in pairs:
            text = Piece(op="added", text=new_keys[j])
            placed.append((j, Change(kind="added", old=None, new=span, pieces=[text])))
        elif j in edited:
            pieces = _pieces(old_keys[pairs[j]], new_keys[j])
            placed.append((j, Change(kind="edited", old=olds[pairs[j]], new=span, pieces=pieces)))
        elif j in moved:
            text = Piece(op="same", text=new_keys[j])
            placed.append((j, Change(kind="moved", old=olds[pairs[j]], new=span, pieces=[text])))
    where = {i: j for j, i in pairs.items()}
    for i in set(range(len(olds))) - set(pairs.values()):
        # A removed clause is shown after the one it used to follow.
        before = max((k for k in where if k < i), default=None)
        spot = -1 if before is None else where[before]
        text = Piece(op="removed", text=old_keys[i])
        change = Change(kind="removed", old=olds[i], new=None, pieces=[text])
        placed.append((spot + 0.5 + i / (10 * len(olds)), change))
    return [change for _, change in sorted(placed, key=lambda p: p[0])]


class Explanation(BaseModel):
    number: int
    effect: Literal["better", "worse", "neutral"] = Field(
        description="For the reader, who is the person being asked to sign."
    )
    summary: str = Field(description="One or two short sentences: what changed and why it matters.")


class Explanations(BaseModel):
    items: list[Explanation]


def explain(
    changes: Sequence[Change], reader: str = "the person signing"
) -> dict[int, Explanation]:
    """Explanations by position in `changes`. Moved clauses need none, because the words are the same."""
    wanted = [i for i, c in enumerate(changes) if c["kind"] != "moved"]
    found: dict[int, Explanation] = {}
    for at in range(0, len(wanted), PER_CALL):
        batch = wanted[at : at + PER_CALL]
        blocks = []
        for i in batch:
            before = " ".join(p["text"] for p in changes[i]["pieces"] if p["op"] != "added")
            after = " ".join(p["text"] for p in changes[i]["pieces"] if p["op"] != "removed")
            blocks.append(f"BEFORE: {before or '(nothing)'}\nAFTER: {after or '(nothing)'}")
        task = (
            "Each numbered passage shows one clause before and after a change, or a clause that was "
            f"added or removed. The reader is {reader}. For every passage, say what changed and "
            "whether it leaves the reader better off, worse off, or neither. Judge only the change."
        )
        reply = model.complete(model.wrap(blocks), task, Explanations)
        for item in reply.items:
            if 1 <= item.number <= len(batch):
                found[batch[item.number - 1]] = item
    return found
