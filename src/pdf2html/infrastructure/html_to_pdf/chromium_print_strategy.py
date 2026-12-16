"""High-fidelity Chromium (QtWebEngine) HTML-to-PDF compilation strategy."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import tempfile
import threading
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
    PageOrientation,
    PageSizePreset,
)
from .pdf_merger import finalize_and_save_pdf
from .pymupdf_story_strategy import PyMuPdfStoryHtmlToPdfStrategy

_IS_OFFSCREEN = os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen"

try:
    if not _IS_OFFSCREEN:
        from PySide6.QtCore import QCoreApplication, QMarginsF, QObject, QUrl, Signal
        from PySide6.QtGui import QPageLayout, QPageSize
        from PySide6.QtWebEngineCore import QWebEnginePage

        _HAS_WEBENGINE = True
    else:
        _HAS_WEBENGINE = False
except Exception:
    _HAS_WEBENGINE = False


@dataclass
class _RenderRequest:
    html_file: Path | None
    html_content: str | None
    base_url_dir: Path | None
    output_tmp_pdf: Path
    page_size: PageSizePreset
    orientation: PageOrientation
    margin_mm: float
    done_event: threading.Event = field(default_factory=threading.Event)
    error: str | None = None


if _HAS_WEBENGINE:

    class _ChromiumPrintBridge(QObject):
        """Main-thread Qt bridge driving QWebEnginePage.printToPdf asynchronously."""

        _enqueue_signal = Signal(object)

        def __init__(self, parent: QObject | None = None) -> None:
            super().__init__(parent)
            self._page: QWebEnginePage | None = None
            self._active: _RenderRequest | None = None
            self._enqueue_signal.connect(self._process_request)

        def submit(self, req: _RenderRequest) -> None:
            self._enqueue_signal.emit(req)

        def _ensure_page(self) -> QWebEnginePage:
            if self._page is None:
                self._page = QWebEnginePage(self)
                self._page.loadFinished.connect(self._on_load_finished)
                self._page.pdfPrintingFinished.connect(self._on_pdf_finished)
            return self._page

        def _process_request(self, req: _RenderRequest) -> None:
            self._active = req
            page = self._ensure_page()
            if req.html_file is not None:
                page.load(QUrl.fromLocalFile(str(req.html_file.resolve())))
            else:
                base = (
                    QUrl.fromLocalFile(str(req.base_url_dir.resolve()) + "/")
                    if req.base_url_dir is not None
                    else QUrl("about:blank")
                )
                page.setHtml(req.html_content or "", base)

        def _on_load_finished(self, ok: bool) -> None:
            req = self._active
            if req is None:
                return
            if not ok:
                req.error = f"Chromium failed to load {req.html_file or 'HTML document'}."
                self._active = None
                req.done_event.set()
                return

            size_map = {
                PageSizePreset.A4: QPageSize.PageSizeId.A4,
                PageSizePreset.LETTER: QPageSize.PageSizeId.Letter,
                PageSizePreset.LEGAL: QPageSize.PageSizeId.Legal,
                PageSizePreset.A3: QPageSize.PageSizeId.A3,
            }
            q_size = QPageSize(size_map.get(req.page_size, QPageSize.PageSizeId.A4))
            q_orient = (
                QPageLayout.Orientation.Landscape
                if req.orientation == PageOrientation.LANDSCAPE
                else QPageLayout.Orientation.Portrait
            )
            m = float(req.margin_mm)
            layout = QPageLayout(
                q_size,
                q_orient,
                QMarginsF(m, m, m, m),
                QPageLayout.Unit.Millimeter,
            )
            page = self._ensure_page()
            page.printToPdf(str(req.output_tmp_pdf), layout)

        def _on_pdf_finished(self, _file_path: str, success: bool) -> None:
            req = self._active
            if req is None:
                return
            if not success:
                req.error = "Chromium printToPdf returned failure."
            self._active = None
            req.done_event.set()


class ChromiumHtmlToPdfStrategy(IHtmlToPdfStrategy):
    """Pixel-perfect Chromium HTML5/CSS3 PDF engine with automatic headless fallback."""

    def __init__(self) -> None:
        self._bridge = None
        self._bridge_lock = threading.Lock()
        self._fallback = PyMuPdfStoryHtmlToPdfStrategy()

    @property
    def metadata(self) -> HtmlToPdfStrategyMetadata:
        return HtmlToPdfStrategyMetadata(
            key="chromium_print",
            name="Chromium High-Fidelity (CSS3 / HTML5)",
            description=(
                "Renders HTML files via Chromium WebEngine for pixel-perfect CSS3, "
                "Flexbox, Grid, SVG, and local asset fidelity (auto-falls back to "
                "MuPDF Story in headless environments)."
            ),
            version="1.0.0",
            author="Pdf2Html Studio",
        )

    def _can_use_chromium(self) -> bool:
        if not _HAS_WEBENGINE:
            return False
        app = QCoreApplication.instance()
        if app is None:
            return False
        if threading.current_thread() is threading.main_thread():
            return False
        return True

    def _get_bridge(self):
        with self._bridge_lock:
            if self._bridge is None:
                app = QCoreApplication.instance()
                self._bridge = _ChromiumPrintBridge()
                if app is not None:
                    self._bridge.moveToThread(app.thread())
            return self._bridge

    def _print_single(
        self,
        req: _RenderRequest,
        cancel_token: CancellationToken | None,
    ) -> bytes:
        bridge = self._get_bridge()
        bridge.submit(req)

        deadline = time.monotonic() + 90.0
        while not req.done_event.wait(timeout=0.05):
            if cancel_token:
                cancel_token.raise_if_cancelled()
            if time.monotonic() > deadline:
                raise TimeoutError("Timed out waiting for Chromium PDF rendering.")

        if req.error:
            raise RuntimeError(req.error)
        return req.output_tmp_pdf.read_bytes()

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

        if not self._can_use_chromium():
            return self._fallback.compile_to_pdf(
                items=items,
                options=options,
                output_pdf_path=output_pdf_path,
                on_progress=on_progress,
                cancel_token=cancel_token,
            )

        started = time.perf_counter()
        if cancel_token:
            cancel_token.raise_if_cancelled()

        def report(fraction: float, msg: str) -> None:
            if on_progress:
                on_progress(max(0.0, min(1.0, fraction)), msg)

        master = pymupdf.open()
        bookmarks: list[tuple[int, str, int]] = []

        try:
            with tempfile.TemporaryDirectory(prefix="pdf2html_chrom_") as tmp_dir_str:
                tmp_dir = Path(tmp_dir_str)

                if options.include_cover_page:
                    report(0.03, "Rendering cover page via Chromium...")
                    cover_html = HtmlCentralizer.build_cover_html(items, options)
                    cover_req = _RenderRequest(
                        html_file=None,
                        html_content=cover_html,
                        base_url_dir=None,
                        output_tmp_pdf=tmp_dir / "cover.pdf",
                        page_size=options.page_size,
                        orientation=options.orientation,
                        margin_mm=options.margin_mm,
                    )
                    cover_bytes = self._print_single(cover_req, cancel_token)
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
                            f"Chromium printing [{idx + 1}/{total}] {item.filename}...",
                        )
                        req = _RenderRequest(
                            html_file=item.source_path,
                            html_content=None,
                            base_url_dir=item.source_path.parent,
                            output_tmp_pdf=tmp_dir / f"part_{idx:04d}.pdf",
                            page_size=options.page_size,
                            orientation=options.orientation,
                            margin_mm=options.margin_mm,
                        )
                        part_bytes = self._print_single(req, cancel_token)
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
                    combined_file = tmp_dir / "centralized.html"
                    combined_file.write_text(combined_html, encoding="utf-8")

                    report(0.45, "Chromium printing centralized HTML...")
                    req = _RenderRequest(
                        html_file=combined_file,
                        html_content=None,
                        base_url_dir=items[0].source_path.parent,
                        output_tmp_pdf=tmp_dir / "combined.pdf",
                        page_size=options.page_size,
                        orientation=options.orientation,
                        margin_mm=options.margin_mm,
                    )
                    combined_bytes = self._print_single(req, cancel_token)
                    start_page = len(master) + 1
                    with pymupdf.open(stream=combined_bytes, filetype="pdf") as part_doc:
                        if len(part_doc) > 0:
                            bookmarks.append(
                                (1, options.document_title or "Combined Content", start_page)
                            )
                            master.insert_pdf(part_doc)

            if cancel_token:
                cancel_token.raise_if_cancelled()

            report(0.94, "Writing bookmarks, page numbers & saving PDF...")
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
