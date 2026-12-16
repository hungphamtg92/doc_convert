"""Shared PDF assembly utilities: page sizes, merging, bookmarks, page numbers, atomic save."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from pdf2html.application.html_centralizer import HtmlCentralizer
from pdf2html.domain.models import (
    HtmlSourceItem,
    HtmlToPdfOptions,
    PageOrientation,
    PageSizePreset,
)

_PAPER_POINTS: dict[PageSizePreset, tuple[float, float]] = {
    PageSizePreset.A4: (595.28, 841.89),
    PageSizePreset.LETTER: (612.0, 792.0),
    PageSizePreset.LEGAL: (612.0, 1008.0),
    PageSizePreset.A3: (841.89, 1190.55),
}

MM_TO_PT = 72.0 / 25.4


def get_page_rect(options: HtmlToPdfOptions) -> pymupdf.Rect:
    """Return a pymupdf.Rect matching the requested page size and orientation."""
    width, height = _PAPER_POINTS.get(options.page_size, _PAPER_POINTS[PageSizePreset.A4])
    if options.orientation == PageOrientation.LANDSCAPE:
        width, height = height, width
    return pymupdf.Rect(0, 0, width, height)


def stamp_page_numbers(doc: pymupdf.Document, margin_mm: float = 14.0) -> None:
    """Stamp subtle footer page numbers ('Page X / Y') onto every page."""
    total = len(doc)
    if total == 0:
        return
    footer_offset = max(14.0, min(28.0, margin_mm * MM_TO_PT * 0.55))
    for page_idx in range(total):
        page = doc[page_idx]
        rect = page.rect
        box = pymupdf.Rect(
            24,
            rect.height - footer_offset - 10,
            rect.width - 24,
            rect.height - 6,
        )
        page.insert_textbox(
            box,
            f"Page {page_idx + 1} / {total}",
            fontsize=8.5,
            fontname="helv",
            color=(0.38, 0.44, 0.53),
            align=pymupdf.TEXT_ALIGN_CENTER,
        )


def finalize_and_save_pdf(
    master: pymupdf.Document,
    bookmarks: list[tuple[int, str, int]],
    items: list[HtmlSourceItem],
    options: HtmlToPdfOptions,
    output_pdf_path: Path,
) -> tuple[Path, int, int, Path | None]:
    """Apply metadata, bookmarks, page numbers, optional centralized HTML, and atomic save."""
    if options.add_page_numbers:
        stamp_page_numbers(master, margin_mm=options.margin_mm)

    if options.add_bookmarks and bookmarks:
        toc = [[level, title, page_num] for level, title, page_num in bookmarks]
        master.set_toc(toc)

    master.set_metadata(
        {
            "title": options.document_title or output_pdf_path.stem,
            "author": options.document_author or "Pdf2Html Studio",
            "creator": "Pdf2Html Studio",
            "producer": "Pdf2Html Studio (PyMuPDF)",
        }
    )

    target = output_pdf_path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(target.suffix + ".tmp")
    master.save(str(tmp_path), deflate=True, garbage=3)
    total_pages = len(master)
    master.close()
    tmp_path.replace(target)
    pdf_size = target.stat().st_size

    centralized_html_path: Path | None = None
    if options.save_centralized_html:
        centralized_html_path = target.with_suffix(".centralized.html")
        centralized = HtmlCentralizer.build_centralized_html(
            items, options, for_preview=False
        )
        centralized_html_path.write_text(centralized, encoding="utf-8")

    return (target, total_pages, pdf_size, centralized_html_path)
