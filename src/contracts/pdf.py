"""PDF bytes to text, page positions, highlight boxes and page images.

The stored text has exactly one character per PDFium character, so a position in the text is also
a position on the page. That is what lets a quote become a highlight.
"""

import ctypes
import io
import re
import threading
from collections import defaultdict
from dataclasses import dataclass

import pypdfium2 as pdfium
from pypdfium2 import raw

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 150
MIN_CHARS_PER_PAGE = 50
PAGE_BREAK = "\n\n"

# ponytail: PDFium is not thread safe, so one lock guards it. Use a process pool if it queues.
_lock = threading.Lock()


class PdfProblem(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Document:
    text: str
    pages: list[tuple[int, int]]
    sizes: list[tuple[float, float]]  # width and height as displayed, in points


@dataclass(frozen=True)
class Box:
    """A rectangle as fractions of the displayed page, measured from the top left."""

    page: int
    x0: float
    y0: float
    x1: float
    y1: float


def _open(data: bytes) -> pdfium.PdfDocument:
    if len(data) > MAX_BYTES:
        raise PdfProblem("too_large", "This file is over 10 MB. Try exporting a smaller PDF.")
    # Some generators put a few bytes before the header, so look a little way in.
    if b"%PDF-" not in data[:1024]:
        raise PdfProblem(
            "not_pdf", "This is not a PDF. Save or export the contract as a PDF first."
        )
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        if raw.FPDF_GetLastError() == raw.FPDF_ERR_PASSWORD or "password" in str(e).lower():
            raise PdfProblem(
                "encrypted", "This PDF has a password. Save a copy without one and upload that."
            ) from e
        raise PdfProblem("not_pdf", "This PDF is damaged and cannot be opened.") from e


def _char(code: int) -> str:
    if code in (0, 13):  # nothing, or the first half of a line ending
        return " "
    if code in (2, 0xFFFE):  # how PDFium marks a hyphen at the end of a line
        return "-"
    if 0xD800 <= code <= 0xDFFF or code > 0x10FFFF:
        return "\ufffd"
    return chr(code)


def _blank_running_lines(pages: list[str]) -> list[str]:
    """Replace repeated headers and footers with spaces.

    They would otherwise sit in the middle of any clause that runs over a page, so a true quote would
    not be found and a moved page break would look like a change. Spaces keep every position valid.
    The first header and the last footer stay, because nothing runs through those.
    """
    seen: dict[tuple[bool, str], list[tuple[int, int, int]]] = defaultdict(list)
    for number, page in enumerate(pages):
        lines = [m.span() for m in re.finditer(r"[^\n]*\S[^\n]*", page)]
        for top, edge in ((True, lines[:3]), (False, lines[3:][-3:])):
            for a, b in edge:
                # Only the page number may differ, once: the last page says "Page 3 of 3".
                key = " ".join(re.sub(rf"\b{number + 1}\b", "#", page[a:b], count=1).split())
                seen[top, key].append((number, a, b))
    blanked = [list(page) for page in pages]
    for (top, _), places in seen.items():
        if len({number for number, *_ in places}) >= max(2, len(pages) / 2):
            for number, a, b in places[1:] if top else places[:-1]:
                blanked[number][a:b] = " " * (b - a)
    return ["".join(page) for page in blanked]


def read_pdf(data: bytes) -> Document:
    with _lock:
        doc = _open(data)
        try:
            if len(doc) > MAX_PAGES:
                raise PdfProblem(
                    "too_long", f"This PDF has over {MAX_PAGES} pages, which is the limit."
                )
            parts, spans, sizes, at = [], [], [], 0
            for page in doc:
                tp = page.get_textpage()
                text = "".join(
                    _char(raw.FPDFText_GetUnicode(tp.raw, i)) for i in range(tp.count_chars())
                )
                spans.append((at, at + len(text)))
                parts.append(text)
                sizes.append(page.get_size())
                at += len(text) + len(PAGE_BREAK)
        finally:
            doc.close()
    if sum(len(p.strip()) for p in parts) < MIN_CHARS_PER_PAGE * max(1, len(parts)):
        raise PdfProblem(
            "scanned",
            "This looks like a scan, so there is no text to read. "
            "Ask for the original file, or export it from Word as a PDF.",
        )
    return Document(PAGE_BREAK.join(_blank_running_lines(parts)), spans, sizes)


def highlight_boxes(data: bytes, doc: Document, start: int, end: int) -> list[Box]:
    """One box per line of text between two positions."""
    boxes = []
    scale = 100_000
    with _lock:
        source = _open(data)
        try:
            for number, (page_start, page_end) in enumerate(doc.pages):
                a, b = max(start, page_start), min(end, page_end)
                if a >= b:
                    continue
                page = source[number]
                tp = page.get_textpage()
                x, y = ctypes.c_int(), ctypes.c_int()
                for i in range(tp.count_rects(a - page_start, b - a)):
                    left, bottom, right, top = tp.get_rect(i)
                    points = []
                    for px, py in ((left, top), (right, bottom)):
                        # PDFium applies the page's crop and rotation, matching render_page.
                        raw.FPDF_PageToDevice(page.raw, 0, 0, scale, scale, 0, px, py, x, y)
                        points.append((x.value / scale, y.value / scale))
                    (xa, ya), (xb, yb) = points
                    x0, x1 = sorted(min(1.0, max(0.0, v)) for v in (xa, xb))
                    y0, y1 = sorted(min(1.0, max(0.0, v)) for v in (ya, yb))
                    if x1 > x0 and y1 > y0:
                        boxes.append(Box(number, x0, y0, x1, y1))
        finally:
            source.close()
    return boxes


def render_page(data: bytes, number: int, width: int = 1400) -> bytes:
    """One page as a WebP image."""
    with _lock:
        source = _open(data)
        try:
            page = source[number]
            image = page.render(scale=width / page.get_width()).to_pil()
        finally:
            source.close()
    out = io.BytesIO()
    image.save(out, "WEBP", quality=88)
    return out.getvalue()
