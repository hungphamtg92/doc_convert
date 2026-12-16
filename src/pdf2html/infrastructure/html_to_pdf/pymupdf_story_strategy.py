"""Ultra-fast pure-C PyMuPDF Story HTML-to-PDF compilation strategy."""

from __future__ import annotations

import io
from pathlib import Path
import time

import pymupdf

from pdf2html.application.html_centralizer import HtmlCentralizer
from pdf2html.domain.interfaces import (
    CancellationToken,
    IHtmlToPdfStrategy,
    ProgressCallback,
)
from pdf2html.domain.models import (
    HtmlSourceItem,
    HtmlToPdfOptions,
    HtmlToPdfResult,
    HtmlToPdfStrategyMetadata,
)
from .pdf_merger import MM_TO_PT, finalize_and_save_pdf, get_page_rect

_DEFAULT_STORY_CSS = """
body {
  font-family: sans-serif;
  font-size: 10.5pt;
  line-height: 1.5;
  color: #111827;
}
h1 { font-size: 18pt; margin: 0.4em 0 0.35em; }
h2 { font-size: 14pt; margin: 0.6em 0 0.3em; }
h3 { font-size: 12pt; margin: 0.5em 0 0.25em; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0; }
th, td { border: 0.5pt solid #cbd5e1; padding: 4pt 6pt; text-align: left; }
img { max-width: 100%; }
pre, code { font-family: monospace; font-size: 9pt; }
"""


def _render_html_to_pdf_bytes(
    html_text: str,
    mediabox: pymupdf.Rect,
    margin_pt: float,
    archive_dir: Path | None = None,
) -> bytes:
    archive = (
        pymupdf.Archive(str(archive_dir))
        if archive_dir is not None and archive_dir.exists()
        else None
    )
    story = pymupdf.Story(
        html=html_text,
        user_css=_DEFAULT_STORY_CSS,
        archive=archive,
    )
    where = pymupdf.Rect(
        margin_pt,
        margin_pt,
        max(margin_pt + 72.0, mediabox.width - margin_pt),
        max(margin_pt + 72.0, mediabox.height - margin_pt),
    )

    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    more = 1
    guard = 0
    while more and guard < 5000:
        guard += 1
        dev = writer.begin_page(mediabox)
        more, _filled = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buffer.getvalue()


class PyMuPdfStoryHtmlToPdfStrategy(IHtmlToPdfStrategy):
    """Fast pure-C MuPDF Story compiler — runs off-thread with zero browser overhead."""

    @property
    def metadata(self) -> HtmlToPdfStrategyMetadata:
        return HtmlToPdfStrategyMetadata(
            key="pymupdf_story",
            name="PyMuPDF Story (Ultra-Fast C Engine)",
            description=(
                "Blazing-fast native C HTML/CSS layout engine powered by MuPDF Story. "
                "Ideal for large folders of reports, docs, or books."
            ),
            version="1.0.0",
            author="Pdf2Html Studio",
        )

    def compile_to_pdf(
        self,
        items: list[HtmlSourceItem],
        options: HtmlToPdfOptions,
        output_pdf_path: Path,
        on_progress: ProgressCallback | None = None,
        cancel_token: CancellationToken | None = None,
    ) -> HtmlToPdfResult:
        if not items:
            raise ValueError("No HTML files selected to compile into PDF.")

        started = time.perf_counter()
        if cancel_token:
            cancel_token.raise_if_cancelled()

        def report(fraction: float, msg: str) -> None:
            if on_progress:
                on_progress(max(0.0, min(1.0, fraction)), msg)

        mediabox = get_page_rect(options)
        margin_pt = max(4.0, options.margin_mm * MM_TO_PT)
        master = pymupdf.open()
        bookmarks: list[tuple[int, str, int]] = []

        try:
            if options.include_cover_page:
                report(0.03, "Generating cover page...")
                cover_html = HtmlCentralizer.build_cover_html(items, options)
                cover_bytes = _render_html_to_pdf_bytes(
                    cover_html, mediabox, margin_pt
                )
                with pymupdf.open(stream=cover_bytes, filetype="pdf") as cover_doc:
                    bookmarks.append((1, options.document_title or "Cover", 1))
                    master.insert_pdf(cover_doc)

            if options.page_break_between_files:
                total = len(items)
                for idx, item in enumerate(items):
                    if cancel_token:
                        cancel_token.raise_if_cancelled()

                    report(
                        0.06 + (0.84 * (idx / max(total, 1))),
                        f"Compiling [{idx + 1}/{total}] {item.filename}...",
                    )
                    html_text = item.source_path.read_text(
                        encoding="utf-8", errors="replace"
                    )
                    part_bytes = _render_html_to_pdf_bytes(
                        html_text,
                        mediabox,
                        margin_pt,
                        archive_dir=item.source_path.parent,
                    )
                    start_page = len(master) + 1
                    with pymupdf.open(stream=part_bytes, filetype="pdf") as part_doc:
                        if len(part_doc) > 0:
                            bookmarks.append((1, item.display_title, start_page))
                            master.insert_pdf(part_doc)
            else:
                report(0.15, f"Centralizing {len(items)} HTML file(s)...")
                combined_opts = options.clone()
                combined_opts.include_cover_page = False
                combined_html = HtmlCentralizer.build_centralized_html(
                    items, combined_opts, for_preview=False
                )
                if cancel_token:
                    cancel_token.raise_if_cancelled()
                report(0.45, "Rendering continuous flow PDF...")
                combined_bytes = _render_html_to_pdf_bytes(
                    combined_html,
                    mediabox,
                    margin_pt,
                    archive_dir=items[0].source_path.parent,
                )
                start_page = len(master) + 1
                with pymupdf.open(stream=combined_bytes, filetype="pdf") as part_doc:
                    if len(part_doc) > 0:
                        bookmarks.append(
                            (1, options.document_title or "Combined Content", start_page)
                        )
                        master.insert_pdf(part_doc)

            if cancel_token:
                cancel_token.raise_if_cancelled()

            report(0.94, "Finalizing bookmarks, page numbers & saving PDF...")
            target, total_pages, pdf_size, centralized_path = finalize_and_save_pdf(
                master=master,
                bookmarks=bookmarks,
                items=items,
                options=options,
                output_pdf_path=output_pdf_path,
            )
        except Exception:
            if not master.is_closed:
                master.close()
            raise

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        report(
            1.0,
            f"Compiled {len(items)} HTML file(s) into {total_pages} page(s) in {elapsed_ms:.0f} ms",
        )

        return HtmlToPdfResult(
            output_pdf_path=target,
            source_files_count=len(items),
            total_pages=total_pages,
            pdf_size_bytes=pdf_size,
            duration_ms=elapsed_ms,
            strategy_used=self.metadata.name,
            bookmarks=bookmarks,
            centralized_html_path=centralized_path,
        )
