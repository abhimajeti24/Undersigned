import io

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas

from contracts import pdf, quotes

FILLER = "This agreement is made between the landlord and the tenant named above."


def make_pdf(pages: list[list[str]], rotate: int = 0, **kw) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, **kw)
    for lines in pages:
        if rotate:
            c.setPageRotation(rotate)
        for i, line in enumerate(lines):
            # reportlab swaps width and height on a turned page, so stay inside the shorter side
            c.drawString(72, (560 if rotate else 760) - 20 * i, line)
        c.showPage()
    c.save()
    return buf.getvalue()


TWO_PAGES = make_pdf([[FILLER, "1. Rent is due monthly."], [FILLER, "2. Pets are not allowed."]])


def test_text_and_page_spans():
    doc = pdf.read_pdf(TWO_PAGES)
    assert len(doc.pages) == 2
    first, second = (doc.text[a:b] for a, b in doc.pages)
    assert "Rent is due monthly." in first and "Pets" not in first
    assert "Pets are not allowed." in second


def test_boxes_land_on_the_right_page_and_place():
    doc = pdf.read_pdf(TWO_PAGES)
    start = doc.text.index("Pets")
    (box,) = pdf.highlight_boxes(TWO_PAGES, doc, start, start + len("Pets are not allowed."))
    assert box.page == 1
    # Drawn at x=72, baseline y=740 on a 595 x 842 page, measured here from the top left.
    assert 0.12 < box.x0 < 0.15 and box.x0 < box.x1 < 1
    assert 0.10 < box.y0 < box.y1 < 0.14


def test_boxes_across_pages_and_lines():
    doc = pdf.read_pdf(TWO_PAGES)
    boxes = pdf.highlight_boxes(
        TWO_PAGES, doc, doc.text.index("1. Rent"), doc.text.index("Pets") + 4
    )
    assert {b.page for b in boxes} == {0, 1}
    assert all(0 <= v <= 1 for b in boxes for v in (b.x0, b.y0, b.x1, b.y1))


def test_rotated_page_boxes_follow_the_rendered_page():
    data = make_pdf([[FILLER, "Pets are not allowed."]], rotate=90)
    doc = pdf.read_pdf(data)
    start = doc.text.index("Pets")
    (box,) = pdf.highlight_boxes(data, doc, start, start + 21)
    # Turned a quarter clockwise, a line of text runs down the page near the right edge.
    assert box.y1 - box.y0 > box.x1 - box.x0
    assert box.x0 > 0.8


def test_text_outside_the_visible_page_has_no_box():
    """The file contains it, but a person looking at the page would never see it."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 760, FILLER)
    c.drawString(72, 5000, "Hidden words sit far above the page.")
    c.save()
    doc = pdf.read_pdf(buf.getvalue())
    start = doc.text.index("Hidden")
    assert pdf.highlight_boxes(buf.getvalue(), doc, start, start + 36) == []


def test_render_gives_an_image():
    assert pdf.render_page(TWO_PAGES, 0, width=400)[:4] == b"RIFF"


@pytest.mark.parametrize(
    "data, code",
    [
        (b"hello, not a pdf", "not_pdf"),
        (b"", "not_pdf"),
        (b"%PDF-1.7 then rubbish", "not_pdf"),
        (make_pdf([[FILLER]], encrypt=StandardEncryption("secret")), "encrypted"),
        (make_pdf([[]]), "scanned"),
        (b"%PDF-" + b"0" * (pdf.MAX_BYTES + 1), "too_large"),
        (make_pdf([[FILLER]] * (pdf.MAX_PAGES + 1)), "too_long"),
    ],
)
def test_problems_are_specific(data, code):
    with pytest.raises(pdf.PdfProblem) as e:
        pdf.read_pdf(data)
    assert e.value.code == code
    assert len(e.value.message) > 20


def test_headers_and_footers_do_not_interrupt_a_clause_that_runs_over_a_page():
    def page(number, *lines):
        return ["Tenancy agreement, 18 Marrow Lane", *lines, "Initials ____", f"Page {number} of 3"]

    doc = pdf.read_pdf(
        make_pdf(
            [
                page(
                    1, "1. The rent is due on the first day.", "2. The Tenant shall repair", "and"
                ),
                page(
                    2, "replace anything broken.", "2 March 2027 540.00", "3. No pets.", "4. Ends"
                ),
                page(3, "on 31 January 2028.", "3 April 2027 540.00", FILLER, FILLER),
            ]
        )
    )
    for quote in ("shall repair and replace anything broken.", "4. Ends on 31 January 2028."):
        start, end = quotes.locate(quote, doc.text)
        assert " ".join(doc.text[start:end].split()) == quote
    assert doc.text.count("Tenancy agreement") == 1 and doc.text.count("Page ") == 1
    assert "2 March 2027 540.00" in doc.text and "3 April 2027 540.00" in doc.text
