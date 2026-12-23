"""Find the dates that matter in a contract, and work out deadlines.

The model finds statements such as "60 days before the end of the term". The reader confirms the
dates they count from. The arithmetic is ordinary code, because a model can get it wrong.
"""

import calendar
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Literal, TypedDict

from pydantic import BaseModel, Field

from contracts import model
from contracts.chunk import Span


class Anchor(BaseModel):
    id: str = Field(description="A short id such as start, end or signed.")
    label: str = Field(description="What happens then, such as 'Lease ends'.")
    day: date | None = Field(
        description="The date, only if the contract states it. Otherwise null."
    )
    quote: model.Quote | None


class Rule(BaseModel):
    label: str = Field(description="What must happen by then, starting with a verb.")
    anchor: str = Field(description="The id of the date this is counted from.")
    direction: Literal["before", "on", "after"]
    amount: int = Field(description="How many units. 0 when direction is on.")
    unit: Literal["day", "business_day", "week", "month", "year"]
    quote: model.Quote


class Extracted(BaseModel):
    anchors: list[Anchor]
    rules: list[Rule]


class FoundAnchor(TypedDict):
    id: str
    label: str
    day: date | None
    quote: Span | None


class FoundRule(TypedDict):
    label: str
    anchor: str
    direction: str
    amount: int
    unit: str
    quote: Span


class Deadline(TypedDict):
    label: str
    day: date
    note: str


TASK = """This is the whole contract. Find the dates and time limits the reader must not miss.

`anchors` are the moments that other dates are counted from, such as the start, the end, or signing. \
Also list a moment with no stated date, such as "the day you move out", with a null day. Work out a \
date only when the contract writes it down. Never calculate one.

`rules` are the time limits: notice periods, option and renewal windows, payment or return deadlines, \
probation, vesting cliffs. Give the number and unit as written. Do not do the arithmetic. Leave out \
payments that simply repeat, such as monthly rent."""


def extract(text: str, spans: Sequence[Span]) -> tuple[list[FoundAnchor], list[FoundRule]]:
    """What the contract says about time. Anything whose quote is not really there is left out."""
    found = model.complete(model.show(text, spans), TASK, Extracted)
    anchors = []
    for a in found.anchors:
        quote = model.verify(a.quote, text, spans)
        # A date with no words behind it may be made up, so the reader is asked for it instead.
        day = a.day if quote else None
        anchors.append(FoundAnchor(id=a.id, label=a.label, day=day, quote=quote))
    known = {a["id"] for a in anchors}
    rules = []
    for r in found.rules:
        quote = model.verify(r.quote, text, spans)
        if quote and r.anchor in known and 0 <= r.amount <= 1000:
            rules.append(FoundRule(**{**r.model_dump(), "quote": quote}))
    return anchors, rules


def _add_months(day: date, months: int) -> date:
    """The same day of another month, or its last day: 31 August minus two months is 30 June."""
    index = day.year * 12 + day.month - 1 + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def resolve_deadline(rule: FoundRule, anchors: dict[str, date | None]) -> date | None:
    """The date a rule points to, or None while the date it counts from is unknown."""
    start = anchors.get(rule["anchor"])
    if start is None:
        return None
    sign = {"before": -1, "on": 0, "after": 1}[rule["direction"]]
    amount = sign * rule["amount"]
    match rule["unit"]:
        case "day":
            return start + timedelta(days=amount)
        case "week":
            return start + timedelta(weeks=amount)
        case "month":
            return _add_months(start, amount)
        case "year":
            return _add_months(start, 12 * amount)
        case "business_day":
            # ponytail: skips weekends only. Public holidays depend on the place, so the app says so.
            day = start
            for _ in range(abs(amount)):
                day += timedelta(days=sign)
                while day.weekday() >= 5:
                    day += timedelta(days=sign)
            return day
    raise ValueError(f"Unknown unit {rule['unit']!r}")


def _escape(text: str) -> str:
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return "\\n".join(text.splitlines())


def _fold(line: str) -> str:
    """Calendar files allow 75 bytes per line. A longer line continues after a space."""
    parts, part = [], ""
    for ch in line:
        if len((part + ch).encode()) > 73:
            parts.append(part)
            part = ""
        part += ch
    return "\r\n ".join([*parts, part])


def to_ics(deadlines: Sequence[Deadline], name: str) -> str:
    """A calendar file with one all-day event per deadline and a reminder a week earlier."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//contract-agent//EN"]
    for i, d in enumerate(deadlines):
        lines += [
            "BEGIN:VEVENT",
            f"UID:{stamp}-{i}@contract-agent",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{d['day']:%Y%m%d}",
            f"DTEND;VALUE=DATE:{d['day'] + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escape(d['label'])}",
            f"DESCRIPTION:{_escape(name + chr(10) + d['note'])}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_escape(d['label'])}",
            "TRIGGER:-P7D",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(map(_fold, lines)) + "\r\n"
