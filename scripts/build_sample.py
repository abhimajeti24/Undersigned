"""Build the public sample: two versions of an invented lease, with a review prepared in advance.

python scripts/build_sample.py

The explanations below were written by hand, not by a model, and the app says so. Everything else
comes from the same code the app runs on a real contract: reading the PDF, finding each quote and
where to highlight it, comparing the versions, and working out the deadlines. The build stops if a
quote is not in the lease word for word.
"""

import io
import json
import sys
from datetime import date
from pathlib import Path

from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from contracts import compare, dates, pdf, quotes, review, web

OUT = Path(__file__).parents[1] / "web" / "public" / "sample"
NAME = "Flat 3, 18 Marrow Lane"

LEASE = [
    (
        "1. The home and the people",
        [
            "1.1 This agreement is between Calderbrook Homes (the Landlord) and Noor Haddad and Tomasz Wilk (together, the Tenant).",
            "1.2 The Landlord lets to the Tenant Flat 3, 18 Marrow Lane, Fenmoor (the Home), including the furniture and equipment listed in the inventory.",
            "1.3 The Tenant shall tell the Landlord in writing about any mistake in the inventory within 7 days after the Start Date. After that, the inventory is taken to be correct.",
        ],
    ),
    (
        "2. How long it lasts",
        [
            "2.1 The tenancy starts on 1 February 2027 (the Start Date) and ends on 31 January 2028 (the End Date).",
            "2.2 Unless the Tenant gives written notice at least 60 days before the End Date, the tenancy renews for a further 12 months on the same terms.",
        ],
    ),
    (
        "3. Rent",
        [
            "3.1 The rent is £1,240 for each month. It is due in advance on the first day of the month by bank transfer.",
            "3.2 The Landlord may increase the rent at any time by giving the Tenant 14 days' written notice.",
            "3.3 If any rent is more than 3 days late, the Tenant shall pay a charge of £25 for each day until it is paid.",
        ],
    ),
    (
        "4. Deposit",
        [
            "4.1 The Tenant shall pay a deposit of £1,430 within 5 working days after signing this agreement.",
            "4.2 The Landlord may take from the deposit any amount the Landlord considers reasonable for damage, cleaning, missing items or unpaid rent.",
        ],
    ),
    (
        "5. Bills",
        [
            "5.1 The Tenant shall pay for electricity, gas, water, internet and council tax for the Home from the Start Date until the End Date.",
            "5.2 The Landlord shall pay for lighting and cleaning the shared areas, and for insuring the building.",
        ],
    ),
    (
        "6. Leaving early",
        [
            "6.1 If the Tenant leaves before the End Date, the Tenant shall go on paying the rent until the End Date, whether or not the Home is let to someone else.",
        ],
    ),
    (
        "7. Repairs",
        [
            "7.1 The Landlord shall keep in good repair the structure and outside of the building, the pipes and wiring, and the equipment for heating and hot water.",
            "7.2 The Landlord shall begin urgent repairs within 48 hours of being told about them. Losing heating, hot water or power is urgent.",
            "7.3 The Tenant shall replace light bulbs and batteries, and shall repair damage caused by the Tenant or the Tenant's visitors. Fair wear and tear is not damage.",
        ],
    ),
    (
        "8. Visits by the Landlord",
        [
            "8.1 The Landlord or the Landlord's agent may enter the Home at any reasonable time to inspect it, to carry out work, or to show it to possible tenants or buyers.",
        ],
    ),
    (
        "9. Living in the Home",
        [
            "9.1 The Tenant may work from the Home, provided no customers visit and no sign is put up.",
            "9.2 The Tenant shall ask the Landlord in writing before keeping a pet or painting a wall. The Landlord shall not refuse without a good reason.",
            "9.3 The Tenant shall not smoke in the Home or in the shared areas, and shall not make noise that disturbs neighbours between 11 pm and 7 am.",
            "9.4 The Tenant shall not sublet the Home or let out a room without the Landlord's written permission.",
        ],
    ),
    (
        "10. More than one tenant",
        [
            "10.1 Where the Tenant is more than one person, each of them is responsible for all of the rent and for every duty in this agreement, together and individually.",
        ],
    ),
    (
        "11. Responsibility",
        [
            "11.1 The Landlord is not responsible for any loss of or damage to the Tenant's belongings in the Home, however it is caused.",
            "11.2 The Tenant should arrange insurance for their own belongings.",
        ],
    ),
    (
        "12. At the end",
        [
            "12.1 The Tenant shall return every key by noon on the End Date and leave the Home clean and empty of belongings.",
            "12.2 A cleaning charge of £180 is payable at the end of the tenancy.",
        ],
    ),
    (
        "13. Changes and notices",
        [
            "13.1 A change to this agreement only counts if the Landlord and the Tenant both sign it.",
            "13.2 A notice under this agreement must be in writing. It may be sent by post or by email to the address given on the signature page.",
        ],
    ),
]

# What the landlord sent back after the tenant asked for changes. Three things got better. Three
# others got worse and nobody mentioned them, which is the reason to compare versions at all.
EDITS = {
    "2.2": "2.2 Unless the Tenant gives written notice at least 90 days before the End Date, the tenancy renews for a further 12 months on the same terms.",
    "3.2": "3.2 The Landlord may increase the rent once in any 12 months, by no more than 4%, by giving the Tenant two months' written notice.",
    "6.1": "6.1 The Tenant may end the tenancy at any time after the first 6 months by giving two months' written notice. No rent is due after the notice ends.",
    "8.1": "8.1 The Landlord or the Landlord's agent may enter the Home at a reasonable time to inspect it, to carry out work, or to show it to possible tenants or buyers, after giving at least 24 hours' written notice, except in an emergency.",
    "9.1": None,
    "12.2": "12.2 A cleaning charge of £220 is payable at the end of the tenancy.",
}
ADDED_AFTER = {
    "4.2": "4.3 The Landlord shall return the deposit, less any amount taken, within 14 days after the End Date."
}

FINDINGS = {
    "rent_increase": (
        "risk",
        "high",
        "Your rent can go up whenever the landlord likes, by any amount, with two weeks' warning.",
        "Ask for one increase a year at most, a limit on the amount, and two months' notice.",
        "The Landlord may increase the rent at any time by giving the Tenant 14 days' written notice.",
    ),
    "early_exit": (
        "risk",
        "high",
        "If you move out early, you owe rent for every month left, even after someone else moves in.",
        "Ask for a break clause, such as two months' notice after the first six months.",
        "If the Tenant leaves before the End Date, the Tenant shall go on paying the rent until the End Date, whether or not the Home is let to someone else.",
    ),
    "deposit_return": (
        "risk",
        "high",
        "The landlord alone decides what to keep. The lease also gives no date for returning the rest.",
        "Ask for deductions to be itemised and for a return date, such as 14 days after you leave.",
        "The Landlord may take from the deposit any amount the Landlord considers reasonable for damage, cleaning, missing items or unpaid rent.",
    ),
    "auto_renew": (
        "risk",
        "medium",
        "Say nothing and you are signed up for another full year. You have to speak up two months before the end.",
        "Ask for it to continue month by month instead.",
        "Unless the Tenant gives written notice at least 60 days before the End Date, the tenancy renews for a further 12 months on the same terms.",
    ),
    "fees": (
        "risk",
        "medium",
        "Rent that is ten days late could cost you £250 on top. There is no upper limit.",
        "Ask for a single fixed late fee, or a cap.",
        "If any rent is more than 3 days late, the Tenant shall pay a charge of £25 for each day until it is paid.",
    ),
    "entry": (
        "risk",
        "medium",
        "They can come in at any reasonable time and do not have to warn you first.",
        "Ask for 24 hours' written notice, except in an emergency.",
        "may enter the Home at any reasonable time to inspect it, to carry out work, or to show it to possible tenants or buyers.",
    ),
    "joint_liability": (
        "risk",
        "medium",
        "If your flatmate stops paying, the landlord can ask you for all £1,240.",
        "This is common in shared homes. Agree with your flatmate what happens if one of you leaves.",
        "each of them is responsible for all of the rent and for every duty in this agreement, together and individually.",
    ),
    "rights_waived": (
        "risk",
        "low",
        "If a leak the landlord ignored ruins your laptop, this says it is not their problem.",
        "Ask to add: unless the Landlord caused it.",
        "The Landlord is not responsible for any loss of or damage to the Tenant's belongings in the Home, however it is caused.",
    ),
    "landlord_ending": (
        "missing",
        "medium",
        "The lease never says when the landlord can ask you to leave, or how much notice you would get.",
        "Ask them to write in the reasons and the notice period.",
        None,
    ),
    "bills": (
        "ok",
        "low",
        "The bills you pay are named, and the landlord covers the shared areas.",
        "",
        "The Tenant shall pay for electricity, gas, water, internet and council tax for the Home from the Start Date until the End Date.",
    ),
    "repairs": (
        "ok",
        "low",
        "The landlord fixes the building, heating and hot water, and must start urgent repairs within 48 hours.",
        "",
        "The Landlord shall begin urgent repairs within 48 hours of being told about them.",
    ),
    "restrictions": (
        "ok",
        "low",
        "You can work from home. Pets and painting need permission, which can't be refused without a good reason.",
        "",
        "The Landlord shall not refuse without a good reason.",
    ),
    "changes": (
        "ok",
        "low",
        "Nothing in the lease can change unless you sign it too.",
        "",
        "A change to this agreement only counts if the Landlord and the Tenant both sign it.",
    ),
}

ANSWERS = [
    (
        "Can I leave before the year is up?",
        "answered",
        "Yes, but it is expensive. You would go on paying the rent until 31 January 2028, even if someone else moves in.",
        [
            "If the Tenant leaves before the End Date, the Tenant shall go on paying the rent until the End Date, whether or not the Home is let to someone else."
        ],
    ),
    (
        "Who fixes the boiler?",
        "answered",
        "The landlord. Losing heating or hot water counts as urgent, so work must begin within 48 hours of you telling them.",
        [
            "the equipment for heating and hot water.",
            "The Landlord shall begin urgent repairs within 48 hours of being told about them. Losing heating, hot water or power is urgent.",
        ],
    ),
    (
        "Can I have a cat?",
        "answered",
        "You need to ask in writing first. The landlord can't say no without a good reason.",
        [
            "The Tenant shall ask the Landlord in writing before keeping a pet or painting a wall. The Landlord shall not refuse without a good reason."
        ],
    ),
    (
        "When do I get my deposit back?",
        "not_in_document",
        "The contract doesn't say. It explains what can be taken from the deposit, but gives no date for returning it.",
        [],
    ),
    (
        "Is there a parking space?",
        "not_in_document",
        "The contract doesn't say. Parking is not mentioned anywhere.",
        [],
    ),
]

ANCHORS = [
    (
        "start",
        "Tenancy starts",
        date(2027, 2, 1),
        "The tenancy starts on 1 February 2027 (the Start Date)",
    ),
    ("end", "Tenancy ends", date(2028, 1, 31), "ends on 31 January 2028 (the End Date)."),
    ("signed", "You sign the lease", None, None),
]
RULES = [
    (
        "Pay the deposit",
        "signed",
        "after",
        5,
        "business_day",
        "The Tenant shall pay a deposit of £1,430 within 5 working days after signing this agreement.",
    ),
    (
        "Report mistakes in the inventory",
        "start",
        "after",
        7,
        "day",
        "The Tenant shall tell the Landlord in writing about any mistake in the inventory within 7 days after the Start Date.",
    ),
    (
        "Give notice if you don't want another year",
        "end",
        "before",
        60,
        "day",
        "Unless the Tenant gives written notice at least 60 days before the End Date, the tenancy renews for a further 12 months on the same terms.",
    ),
    (
        "Return the keys by noon",
        "end",
        "on",
        0,
        "day",
        "The Tenant shall return every key by noon on the End Date and leave the Home clean and empty of belongings.",
    ),
]

CHANGED = {  # by the number of the clause
    "2.2": (
        "worse",
        "You now have to give notice a month earlier, by 2 November 2027, or you are signed up for another year.",
    ),
    "3.2": (
        "better",
        "Rent can now rise only once a year, by 4% at most, with two months' notice. Before, it could rise at any time.",
    ),
    "4.3": ("better", "This is new. The deposit has to come back within 14 days of the end."),
    "6.1": (
        "better",
        "You can now leave after six months with two months' notice. Before, you owed rent for the whole year.",
    ),
    "8.1": ("better", "They now have to give 24 hours' written notice before coming in."),
    "9.1": ("worse", "The line saying you may work from home has been taken out."),
    "12.2": ("worse", "The cleaning charge went up by £40."),
}


def version(edited: bool) -> list:
    if not edited:
        return LEASE
    sections = []
    for title, items in LEASE:
        kept = []
        for item in items:
            number = item.split()[0]
            text = EDITS.get(number, item)
            kept += [t for t in (text, ADDED_AFTER.get(number)) if t]
        sections.append((title, kept))
    return sections


def make_pdf(sections: list) -> bytes:
    base = ParagraphStyle("base", fontName="Times-Roman", fontSize=11, leading=15.5, spaceAfter=6)
    clause = ParagraphStyle("clause", base, leftIndent=26, firstLineIndent=-26)
    heading = ParagraphStyle(
        "heading", base, fontName="Times-Bold", spaceBefore=9, spaceAfter=4, keepWithNext=1
    )
    title = ParagraphStyle(
        "title", base, fontName="Times-Bold", fontSize=17, leading=22, alignment=TA_CENTER
    )
    centre = ParagraphStyle("centre", base, alignment=TA_CENTER, spaceAfter=18)
    story = [
        Paragraph("Residential Tenancy Agreement", title),
        Paragraph(NAME + ", Fenmoor", centre),
    ]
    for name, items in sections:
        story.append(Paragraph(name, heading))
        for item in items:
            story.append(Paragraph(item, clause))
    story += [
        Spacer(1, 26),
        Paragraph(
            "Signed by the Landlord ______________________________ Date ______________", base
        ),
        Spacer(1, 14),
        Paragraph(
            "Signed by the Tenant ________________________________ Date ______________", base
        ),
        Spacer(1, 14),
        Paragraph(
            "Signed by the Tenant ________________________________ Date ______________", base
        ),
    ]

    def footer(canvas, doc):
        canvas.setFont("Times-Roman", 9)
        canvas.drawCentredString(
            A4[0] / 2,
            12 * mm,
            f"Page {doc.page}. Sample document. The people, company and address are invented.",
        )

    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        title="Sample tenancy agreement",
        author="Sample",
        leftMargin=26 * mm,
        rightMargin=26 * mm,
        topMargin=24 * mm,
        bottomMargin=24 * mm,
        invariant=1,
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = {"v1": make_pdf(version(False)), "v2": make_pdf(version(True))}
    docs = {k: pdf.read_pdf(v) for k, v in data.items()}
    web._pdf = lambda _, contract: data[contract]  # the app reads PDFs from the database
    contracts = {
        k: {
            "id": k,
            "text": d.text,
            "pages": [(*p, *s) for p, s in zip(d.pages, d.sizes, strict=True)],
        }
        for k, d in docs.items()
    }

    def find(words: str | None) -> tuple[int, int] | None:
        if words is None:
            return None
        text = docs["v1"].text
        span = quotes.locate(words, text, (0, len(text)))
        if span is None:
            sys.exit(f"Not in the lease: {words}")
        return span

    checks = [(g, c) for g in review.checklist("lease")["groups"] for c in g["checks"]]
    findings = []
    for group, check in checks:
        outcome, severity, explanation, suggestion, words = FINDINGS[check["id"]]
        findings.append(
            {
                "check_id": check["id"],
                "title": check["title"],
                "group": group["name"],
                "outcome": outcome,
                "severity": severity,
                "explanation": explanation,
                "suggestion": suggestion,
                "span": find(words),
            }
        )
    findings.sort(
        key=lambda f: (
            review.ORDER[f["outcome"]],
            review.SEVERITY[f["severity"]],
            (f["span"] or (0,))[0],
        )
    )
    for f in findings:
        span = f.pop("span")
        f["evidence"] = web.evidence("", contracts["v1"], span)

    timeline = {
        "anchors": [
            {"id": i, "label": label, "day": day and day.isoformat(), "quote": find(words)}
            for i, label, day, words in ANCHORS
        ],
        "rules": [
            {
                "label": label,
                "anchor": a,
                "direction": d,
                "amount": n,
                "unit": u,
                "quote": find(words),
            }
            for label, a, d, n, u, words in RULES
        ],
    }
    contracts["v1"]["timeline"] = timeline
    changes, explanations = [], {}
    for i, c in enumerate(compare.diff_clauses(docs["v1"].text, docs["v2"].text)):
        old, new = (
            web.evidence("", contracts["v1"], c["old"]),
            web.evidence("", contracts["v2"], c["new"]),
        )
        changes.append({"kind": c["kind"], "pieces": c["pieces"], "old": old, "new": new})
        effect, summary = CHANGED.pop((new or old)["text"].split()[0])
        explanations[str(i)] = {"effect": effect, "summary": summary}
    if CHANGED:
        sys.exit(f"No difference found for clauses {list(CHANGED)}")

    sample = {
        "contract": {
            "id": "sample",
            "name": NAME,
            "kind": "lease",
            "created_at": "2026-12-23T09:00:00Z",
            "pages": docs["v1"].sizes,
            "review": {
                "id": "sample",
                "stage": "decisions",
                "guess": "lease",
                "kind": "lease",
                "decisions": None,
                "problem": None,
                "updated_at": "2026-12-23T09:00:00Z",
                "options": review.kinds(),
                "findings": findings,
            },
            "dates": web.show_dates("", contracts["v1"]),
        },
        "other": {"id": "sample-v2", "name": NAME + ", second draft", "pages": docs["v2"].sizes},
        "compare": {"changes": changes, "explanations": explanations},
        "answers": [
            {
                "question": q,
                "status": status,
                "text": text,
                "read_everything": status != "answered",
                "quotes": [web.evidence("", contracts["v1"], find(w)) for w in words],
            }
            for q, status, text, words in ANSWERS
        ],
    }
    (OUT / "sample.json").write_text(
        json.dumps(sample, default=str, ensure_ascii=False), encoding="utf-8"
    )
    shown = [
        d
        for d in (*sample["contract"]["dates"]["anchors"], *sample["contract"]["dates"]["rules"])
        if d["day"]
    ]
    chosen = [
        {
            "label": d["label"],
            "day": date.fromisoformat(str(d["day"])),
            "note": d["evidence"]["text"],
        }
        for d in shown
    ]
    (OUT / "dates.ics").write_bytes(dates.to_ics(chosen, NAME).encode())
    for key, content in data.items():
        (OUT / f"lease-{key}.pdf").write_bytes(content)
        for n in range(len(docs[key].pages)):
            (OUT / f"{key}-{n}.webp").write_bytes(pdf.render_page(content, n, 1400))
    print(
        {k: len(d.pages) for k, d in docs.items()},
        "pages,",
        len(findings),
        "findings,",
        len(changes),
        "changes",
    )


if __name__ == "__main__":
    main()
