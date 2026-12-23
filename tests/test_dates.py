from datetime import date

import pytest

from contracts import dates, model

TEXT = "The lease ends on 31 August 2027. The Tenant must give notice 60 days before the end."


def rule(amount, unit, direction="before", anchor="end"):
    return {
        "label": "x",
        "anchor": anchor,
        "direction": direction,
        "amount": amount,
        "unit": unit,
        "quote": (0, 1),
    }


@pytest.mark.parametrize(
    "start, amount, unit, direction, expected",
    [
        (date(2027, 8, 31), 60, "day", "before", date(2027, 7, 2)),
        (date(2027, 8, 31), 2, "month", "before", date(2027, 6, 30)),
        (date(2027, 1, 31), 1, "month", "after", date(2027, 2, 28)),
        (date(2028, 2, 29), 1, "year", "after", date(2029, 2, 28)),
        (date(2027, 1, 15), 1, "month", "before", date(2026, 12, 15)),
        (date(2027, 8, 31), 2, "week", "before", date(2027, 8, 17)),
        (date(2027, 1, 1), 5, "business_day", "after", date(2027, 1, 8)),  # from a Friday
        (date(2027, 1, 4), 1, "business_day", "before", date(2027, 1, 1)),  # from a Monday
        (date(2027, 8, 31), 0, "day", "on", date(2027, 8, 31)),
    ],
)
def test_arithmetic(start, amount, unit, direction, expected):
    assert dates.resolve_deadline(rule(amount, unit, direction), {"end": start}) == expected


def test_an_unknown_start_gives_no_date():
    assert dates.resolve_deadline(rule(1, "day"), {"end": None}) is None
    assert dates.resolve_deadline(rule(1, "day", anchor="missing"), {}) is None


def test_only_supported_statements_are_kept(monkeypatch):
    def quote(words):
        return {"passage": 1, "words": words}

    good = {
        "direction": "before",
        "amount": 60,
        "unit": "day",
        "quote": quote("give notice 60 days before the end"),
    }
    reply = {
        "anchors": [
            {
                "id": "end",
                "label": "Lease ends",
                "day": "2027-08-31",
                "quote": quote("ends on 31 August 2027"),
            },
            {
                "id": "start",
                "label": "Lease starts",
                "day": "2026-09-01",
                "quote": quote("starts on 1 September 2026"),
            },
        ],
        "rules": [
            {"label": "Give notice", "anchor": "end", **good},
            {"label": "Counted from nowhere", "anchor": "nope", **good},
            {
                "label": "Invented",
                "anchor": "end",
                **good,
                "quote": quote("pay a fee of 500 dollars"),
            },
        ],
    }
    monkeypatch.setattr(model, "complete", lambda c, t, schema: schema.model_validate(reply))
    anchors, rules = dates.extract(TEXT, [(0, len(TEXT))])
    assert [a["day"] for a in anchors] == [date(2027, 8, 31), None]
    assert [r["label"] for r in rules] == ["Give notice"]
    known = {a["id"]: a["day"] for a in anchors}
    assert dates.resolve_deadline(rules[0], known) == date(2027, 7, 2)


def test_calendar_file():
    label = "Give notice, in writing; by post\\email " + "é" * 60
    text = dates.to_ics(
        [{"label": label, "day": date(2027, 12, 31), "note": "line one\nline two"}], "My lease"
    )
    lines = text.split("\r\n")
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-2:] == ["END:VCALENDAR", ""]
    assert all(len(line.encode()) <= 75 for line in lines) and "\n" not in "".join(lines)
    unfolded = text.replace("\r\n ", "").split("\r\n")
    assert "DTSTART;VALUE=DATE:20271231" in unfolded and "DTEND;VALUE=DATE:20280101" in unfolded
    summary = "Give notice\\, in writing\\; by post\\\\email " + "é" * 60
    assert f"SUMMARY:{summary}" in unfolded
    assert "DESCRIPTION:My lease\\nline one\\nline two" in unfolded
