"""The landing page quotes the sample contract by hand. This fails when the two stop agreeing."""

import html
import json
import re
from datetime import date
from pathlib import Path

WEB = Path(__file__).parents[1] / "web"
PAGE = (WEB / "index.html").read_text(encoding="utf-8")
SAMPLE = json.loads((WEB / "public/sample/sample.json").read_text(encoding="utf-8"))
BODY = PAGE[PAGE.index("<body") :]
TEXT = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", BODY)).split())
FINDINGS = SAMPLE["contract"]["review"]["findings"]
CHANGES = SAMPLE["compare"]["changes"]
EFFECTS = [SAMPLE["compare"]["explanations"][str(i)]["effect"] for i in range(len(CHANGES))]


def outcomes(name):
    return [f for f in FINDINGS if f["outcome"] == name]


def test_counts_match_the_review():
    assert len(outcomes("risk")) == 8 and "Eight clauses to raise." in TEXT
    assert len(outcomes("missing")) == 1 and "One that isn't there." in TEXT
    better, worse = EFFECTS.count("better"), EFFECTS.count("worse")
    assert f"{len(CHANGES)} changes. {better} better for you, {worse} worse." in TEXT


def test_quoted_clause_is_in_the_lease():
    quoted = re.search(r'class="quoted">“(.+?)”', PAGE)[1]
    assert any(quoted in c["old"]["text"] for c in CHANGES if c["old"])


def test_marks_sit_on_the_changed_clauses():
    for side, name in (("old", "v1"), ("new", "v2")):
        block = PAGE[PAGE.index(f"/sample/{name}-0.webp", PAGE.index('class="draft')) :]
        block = block[: block.index("</div>")]
        shown = [
            (kind, float(left), float(top))
            for kind, left, top in re.findall(
                r'<i class="(\w+)" style="left: ([\d.]+)%; top: ([\d.]+)%', block
            )
        ]
        expected = [
            (effect, round(box[1] * 100, 1), round(box[2] * 100, 1))
            for change, effect in zip(CHANGES, EFFECTS)
            for box in (change[side] or {"boxes": []})["boxes"]
            if box[0] == 0
        ]
        assert shown == expected


def test_dates_match_the_calendar_file():
    calendar = (WEB / "public/sample/dates.ics").read_text(encoding="utf-8")
    in_calendar = set(re.findall(r"DTSTART;VALUE=DATE:(\d{8})", calendar))
    on_page = re.findall(r'<time datetime="([\d-]+)">([^<]+)</time>', PAGE)
    assert {d.replace("-", "") for d, _ in on_page} == in_calendar
    for iso, words in on_page:
        day = date.fromisoformat(iso)
        assert words == f"{day.day} {day:%B %Y}"


def test_every_pocket_has_its_finding():
    pockets = sorted(int(n) for n in re.findall(r'data-pocket="(\d+)"', PAGE))
    assert pockets == list(range(10))


def test_house_style():
    assert not re.search("[–—]", TEXT)
