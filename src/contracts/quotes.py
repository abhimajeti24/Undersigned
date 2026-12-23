"""Find the words a model claims to be quoting.

This is the check behind the product's main promise. If it returns None, the quote is not shown.
"""

import unicodedata

MIN_LENGTH = 12
_SAME = str.maketrans(
    {"‘": "'", "’": "'", "‚": "'", "“": '"', "”": '"', "„": '"', "′": "'", "″": '"'}
)


def _normalise(text: str) -> tuple[str, list[int]]:
    """Text without layout, plus the original position of every character kept.

    Spaces, line breaks and all dashes go, because PDFs add and drop them at line ends. Every
    letter, digit and other mark stays, so changing a word or a number still fails the match.
    """
    chars: list[str] = []
    positions: list[int] = []
    for i, original in enumerate(text):
        for c in unicodedata.normalize("NFKC", original.translate(_SAME)).casefold():
            if c.isspace() or unicodedata.category(c) in ("Pd", "Cf", "Cc") or c == "\u2212":
                continue
            chars.append(c)
            positions.append(i)
    return "".join(chars), positions


def locate(quote: str, text: str, near: tuple[int, int] | None = None) -> tuple[int, int] | None:
    """The start and end of `quote` in `text`, or None. `near` chooses between repeats."""
    needle, _ = _normalise(quote)
    if len(needle) < MIN_LENGTH:
        return None
    haystack, positions = _normalise(text)
    spans = []
    at = haystack.find(needle)
    while at != -1:
        spans.append((positions[at], positions[at + len(needle) - 1] + 1))
        at = haystack.find(needle, at + 1)
    if not spans:
        return None
    if near is None:
        return spans[0]
    middle = sum(near) / 2
    return min(spans, key=lambda s: abs(sum(s) / 2 - middle))
