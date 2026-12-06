"""Turn a PDF into ordered text lines with layout hints (PyMuPDF).

Each line keeps its left edge (x0), whether it is mostly bold, and the links
that sit on it. The resume parser uses these hints to tell headings from
bullet points and wrapped text. Text is NFKC-normalised so ligatures such as
"ﬁ" become "fi".
"""

import unicodedata
from dataclasses import dataclass, field

import pymupdf

BOLD_FLAG = 16  # pymupdf.TEXT_FONT_BOLD


@dataclass
class Line:
    text: str
    x0: float = 0.0
    y0: float = 0.0
    page: int = 0
    bold: bool = False
    starts_bold: bool = False
    size: float = 10.0
    links: list[str] = field(default_factory=list)


class PdfError(Exception):
    """The file is not a usable PDF. The message is safe to show the user."""


def clean_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = s.replace(" ", " ").replace("�", " ")
    return " ".join(s.split())


def _is_bold(span: dict) -> bool:
    return bool(span["flags"] & BOLD_FLAG) or "bold" in span.get("font", "").lower()


def open_pdf(data: bytes) -> pymupdf.Document:
    if not data.startswith(b"%PDF-"):
        raise PdfError("This file is not a PDF.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001 - any parser failure means "broken file"
        raise PdfError("This PDF is damaged and cannot be opened.") from e
    if doc.needs_pass:
        doc.close()
        raise PdfError("This PDF is password-protected. Upload a copy without a password.")
    return doc


def extract_lines(doc: pymupdf.Document, max_pages: int) -> list[Line]:
    """Lines in reading order. Pieces at the same height are joined into one line."""
    out: list[Line] = []
    for page_no in range(min(doc.page_count, max_pages)):
        page = doc[page_no]
        links = [(lk["from"], lk["uri"]) for lk in page.get_links() if lk.get("uri")]
        pieces: list[_Piece] = []
        for block in page.get_text("dict", sort=True)["blocks"]:
            for ln in block.get("lines", []):
                spans = [s for s in ln["spans"] if s["text"].strip()]
                if not spans:
                    continue
                x0, y0, _x1, y1 = ln["bbox"]
                pieces.append(
                    _Piece(
                        y0=y0, y1=y1, x0=x0,
                        text="".join(s["text"] for s in ln["spans"]),
                        bold_chars=sum(len(s["text"].strip()) for s in spans if _is_bold(s)),
                        all_chars=sum(len(s["text"].strip()) for s in spans),
                        size=max(s["size"] for s in spans),
                        first_bold=_is_bold(spans[0]),
                    )
                )  # fmt: skip

        # Merge pieces that share a baseline (e.g. a title and a right-aligned date).
        pieces.sort(key=lambda p: (round(p.y0), p.x0))
        merged: list[_Piece] = []
        for p in pieces:
            last = merged[-1] if merged else None
            if last and abs(last.y0 - p.y0) < 2.5:
                last.text += "  " + p.text
                last.bold_chars += p.bold_chars
                last.all_chars += p.all_chars
                last.size = max(last.size, p.size)
                last.y1 = max(last.y1, p.y1)
            else:
                merged.append(p)

        for p in merged:
            cleaned = clean_text(p.text)
            if not cleaned:
                continue
            mid = (p.y0 + p.y1) / 2
            out.append(
                Line(
                    text=cleaned,
                    x0=p.x0,
                    y0=p.y0,
                    page=page_no,
                    bold=p.all_chars > 0 and p.bold_chars / p.all_chars >= 0.6,
                    starts_bold=p.first_bold,
                    size=p.size,
                    links=[uri for rect, uri in links if rect.y0 - 1 <= mid <= rect.y1 + 1],
                )
            )
    return out


@dataclass
class _Piece:
    y0: float
    y1: float
    x0: float
    text: str
    bold_chars: int
    all_chars: int
    size: float
    first_bold: bool
