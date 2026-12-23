"""Split contract text into spans. A span is a (start, end) position, so nothing is copied or lost."""

import re

Span = tuple[int, int]

# A line that opens a new clause: "12.", "4.1", "Section 3", "(a)", or a short line in capitals.
_HEADING = re.compile(
    r"^[ \t]*(?:"
    r"\d{1,3}(?:\.\d{1,3})*[.)]?[ \t]+\S"
    r"|(?:article|section|clause|schedule|appendix|part)[ \t]+[\dA-Z]"
    r"|\([a-z]{1,4}\)[ \t]"
    r"|[A-Z][A-Z0-9 ,&'/-]{3,70}[ \t]*$"
    r")",
    re.MULTILINE | re.IGNORECASE,
)
_CAPITALS = re.compile(r"^[ \t]*[A-Z][A-Z0-9 ,&'/-]{3,70}[ \t]*$")
_BREAKS = (re.compile(r"\n\s*\n"), re.compile(r"[.;:]\s+"), re.compile(r"\s+"))


def fixed(text: str, size: int = 500) -> list[Span]:
    return [(i, min(i + size, len(text))) for i in range(0, len(text), size)]


def _starts(text: str) -> list[int]:
    starts = [0]
    for m in _HEADING.finditer(text):
        line = text[m.start() : text.find("\n", m.start()) % (len(text) + 1)]
        # IGNORECASE is wanted for "Section 3" but would let any short line pass as capitals.
        opens_with_number = re.match(
            r"\s*(?:\d|\(|article|section|clause|schedule|appendix|part)", line, re.IGNORECASE
        )
        if m.start() > starts[-1] and (opens_with_number or _CAPITALS.match(line)):
            starts.append(m.start())
    return starts


def _split_long(text: str, start: int, end: int, limit: int) -> list[Span]:
    """Cut at the last paragraph, sentence or space that fits."""
    spans = []
    while end - start > limit:
        cut = start + limit
        for pattern in _BREAKS:
            ends = [m.end() for m in pattern.finditer(text, start + limit // 2, start + limit)]
            if ends:
                cut = ends[-1]
                break
        spans.append((start, cut))
        start = cut
    return [*spans, (start, end)]


def clauses(text: str, max_chars: int = 1200, min_chars: int = 200) -> list[Span]:
    """Split where clauses begin, joining tiny ones and cutting long ones."""
    if not text:
        return []
    starts = _starts(text)
    joined: list[list[int]] = []
    for start, end in zip(starts, [*starts[1:], len(text)]):
        small = joined and joined[-1][1] - joined[-1][0] < min_chars
        if small and end - joined[-1][0] <= max_chars:
            joined[-1][1] = end
        else:
            joined.append([start, end])
    return [s for a, b in joined for s in _split_long(text, a, b, max_chars)]
