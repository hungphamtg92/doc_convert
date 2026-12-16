"""Live HTML Preview, Split PDF-vs-HTML View, and HTML Source & Inspector Panel."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import webbrowser

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from pdf2html.domain.models import ConversionJob, ConversionResult

# Use QtWebEngineView for full Chromium HTML5/CSS3 rendering when available
# and not running in offscreen headless mode (avoids GPU crashes in CI tests).
_IS_OFFSCREEN = os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen"
try:
    if not _IS_OFFSCREEN:
        from PySide6.QtWebEngineWidgets import QWebEngineView  # type: ignore

        HAS_WEBENGINE = True
    else:
        QWebEngineView = None
        HAS_WEBENGINE = False
except Exception:
    QWebEngineView = None
    HAS_WEBENGINE = False

_MAX_INLINE_SOURCE_CHARS = 250_000


class _HtmlRenderSurface(QWidget):
    """Adapter widget wrapping QWebEngineView (Chromium) with QTextBrowser fallback."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        if HAS_WEBENGINE and QWebEngineView is not None:
            self._view = QWebEngineView(self)
            self._uses_webengine = True
        else:
            browser = QTextBrowser(self)
            browser.setOpenExternalLinks(True)
            self._view = browser
            self._uses_webengine = False

        self._layout.addWidget(self._view)
        self._current_html = ""

    @property
    def uses_webengine(self) -> bool:
        return self._uses_webengine

    def set_viewport_width(self, width_px: int | None) -> None:
        if width_px is None:
            self._view.setMinimumWidth(0)
            self._view.setMaximumWidth(16_777_215)
        else:
            self._view.setMinimumWidth(min(width_px, 420))
            self._view.setMaximumWidth(width_px)

    def set_html(self, html_content: str, base_dir: Path | None = None) -> None:
        self._current_html = html_content
        if self._uses_webengine:
            base_url = (
                QUrl.fromLocalFile(str(base_dir) + "/")
                if base_dir is not None
                else QUrl("about:blank")
            )
            self._view.setHtml(html_content, base_url)
        else:
            self._view.setHtml(html_content)

    def show_placeholder(self, message: str) -> None:
        placeholder_html = (
            "<!DOCTYPE html><html><body style='margin:0;height:100vh;display:flex;"
            "align-items:center;justify-content:center;background:#0c1425;"
            "color:#94a3b8;font-family:Segoe UI,sans-serif;'>"
            f"<div style='text-align:center;max-width:420px;padding:24px;'>"
            f"<h2 style='color:#e2e8f0;margin-bottom:8px;'>Pdf2Html Studio</h2>"
            f"<p style='line-height:1.6;'>{message}</p></div></body></html>"
        )
        self.set_html(placeholder_html)


class LivePreviewPanel(QFrame):
    """Center workspace: Live HTML5 Preview, Split PDF vs HTML, and Source Inspector."""

    pdf_page_requested = Signal(str, int, float)  # job_id, 0-based page_index, zoom

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panelCard")

        self._current_job: ConversionJob | None = None
        self._current_result: ConversionResult | None = None
        self._current_pdf_page: int = 0
        self._full_source_loaded: bool = False
        self._temp_preview_file: Path | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # ── Header bar with responsive viewport switcher & browser launch ─────
        header = QHBoxLayout()
        title = QLabel("LIVE PREVIEW & INSPECTOR")
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch()

        self._vp_group = QButtonGroup(self)
        for label, width in (("Desktop", None), ("Tablet", 768), ("Mobile", 390)):
            btn = QPushButton(label)
            btn.setObjectName("segmentButton")
            btn.setCheckable(True)
            btn.setProperty("vp_width", width)
            if width is None:
                btn.setChecked(True)
            btn.clicked.connect(self._on_viewport_clicked)
            self._vp_group.addButton(btn)
            header.addWidget(btn)

        self._open_browser_btn = QPushButton("Open in Browser")
        self._open_browser_btn.setEnabled(False)
        self._open_browser_btn.clicked.connect(self._open_in_browser)
        header.addWidget(self._open_browser_btn)
        root.addLayout(header)

        # ── Inspector Metrics Bar ─────────────────────────────────────────────
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(6)
        self._pill_strategy = QLabel("Engine: —")
        self._pill_time = QLabel("Time: —")
        self._pill_pages = QLabel("Pages: —")
        self._pill_words = QLabel("Words: —")
        self._pill_images = QLabel("Images: —")
        self._pill_size = QLabel("HTML: —")
        for pill in (
            self._pill_strategy,
            self._pill_time,
            self._pill_pages,
            self._pill_words,
            self._pill_images,
            self._pill_size,
        ):
            pill.setObjectName("metricPill")
            metrics_row.addWidget(pill)
        metrics_row.addStretch()
        root.addLayout(metrics_row)

        # ── Tabbed Views ──────────────────────────────────────────────────────
        self._tabs = QTabWidget()
        self._tabs.currentChanged.connect(self._on_tab_changed)

        # Tab 1: Full Live HTML Preview
        self._live_surface = _HtmlRenderSurface()
        self._live_surface.show_placeholder(
            "Drag & drop PDF files on the left panel to see an instant, live HTML5 preview."
        )
        self._tabs.addTab(self._live_surface, "Live HTML Preview")

        # Tab 2: Split Original PDF vs. Converted HTML
        split_container = QWidget()
        split_layout = QVBoxLayout(split_container)
        split_layout.setContentsMargins(6, 6, 6, 6)
        split_layout.setSpacing(6)

        pdf_controls = QHBoxLayout()
        self._prev_page_btn = QPushButton("◀ Prev")
        self._prev_page_btn.clicked.connect(lambda: self._step_pdf_page(-1))
        pdf_controls.addWidget(self._prev_page_btn)

        self._page_indicator = QLabel("Page 0 / 0")
        self._page_indicator.setObjectName("mutedLabel")
        pdf_controls.addWidget(self._page_indicator)

        self._next_page_btn = QPushButton("Next ▶")
        self._next_page_btn.clicked.connect(lambda: self._step_pdf_page(1))
        pdf_controls.addWidget(self._next_page_btn)

        pdf_controls.addSpacing(12)
        pdf_controls.addWidget(QLabel("Zoom:"))
        self._zoom_combo = QComboBox()
        for pct, z in (("75%", 1.0), ("100%", 1.35), ("125%", 1.7), ("150%", 2.1)):
            self._zoom_combo.addItem(pct, z)
        self._zoom_combo.setCurrentIndex(1)
        self._zoom_combo.currentIndexChanged.connect(lambda _: self._request_current_pdf_page())
        pdf_controls.addWidget(self._zoom_combo)
        pdf_controls.addStretch()
        split_layout.addLayout(pdf_controls)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._pdf_scroll = QScrollArea()
        self._pdf_scroll.setWidgetResizable(True)
        self._pdf_scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pdf_image_label = QLabel("Select a PDF to compare original pages side-by-side.")
        self._pdf_image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pdf_image_label.setStyleSheet("padding: 16px; color: #94a3b8;")
        self._pdf_scroll.setWidget(self._pdf_image_label)
        splitter.addWidget(self._pdf_scroll)

        self._split_html_surface = _HtmlRenderSurface()
        self._split_html_surface.show_placeholder("Converted HTML appears here.")
        splitter.addWidget(self._split_html_surface)
        splitter.setSizes([450, 450])
        split_layout.addWidget(splitter, 1)
        self._tabs.addTab(split_container, "Split PDF vs. HTML")

        # Tab 3: HTML Source & Pipeline Inspector
        source_container = QWidget()
        source_layout = QVBoxLayout(source_container)
        source_layout.setContentsMargins(8, 8, 8, 8)
        source_layout.setSpacing(6)

        src_bar = QHBoxLayout()
        self._pipeline_summary = QLabel("Applied pipeline: —")
        self._pipeline_summary.setObjectName("mutedLabel")
        src_bar.addWidget(self._pipeline_summary, 1)

        self._load_full_btn = QPushButton("Load Full Source")
        self._load_full_btn.setVisible(False)
        self._load_full_btn.clicked.connect(self._load_full_source)
        src_bar.addWidget(self._load_full_btn)

        self._copy_html_btn = QPushButton("Copy HTML")
        self._copy_html_btn.clicked.connect(self._copy_source_to_clipboard)
        src_bar.addWidget(self._copy_html_btn)
        source_layout.addLayout(src_bar)

        self._source_editor = QPlainTextEdit()
        self._source_editor.setReadOnly(True)
        self._source_editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont("Cascadia Code", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self._source_editor.setFont(mono)
        source_layout.addWidget(self._source_editor, 1)
        self._tabs.addTab(source_container, "HTML Source & Inspector")

        root.addWidget(self._tabs, 1)

    # ── Public API ────────────────────────────────────────────────────────────

    def set_job(self, job: ConversionJob | None) -> None:
        self._current_job = job
        self._current_pdf_page = 0
        if job is None:
            self._current_result = None
            self._open_browser_btn.setEnabled(False)
            self._reset_metrics()
            self._live_surface.show_placeholder(
                "Import one or more PDFs to start converting with live HTML preview."
            )
            self._split_html_surface.show_placeholder("No PDF selected.")
            self._source_editor.clear()
            self._pdf_image_label.setText("No PDF selected.")
            self._update_page_controls()
            return

        self._update_page_controls()
        if self._tabs.currentIndex() == 1 and job.metadata.page_count > 0:
            self._request_current_pdf_page()

        if job.result is not None:
            self.display_result(job.result)
        else:
            self._live_surface.show_placeholder(
                f"Converting <b>{job.filename}</b>..."
            )

    def display_result(self, result: ConversionResult) -> None:
        self._current_result = result
        self._full_source_loaded = False
        self._open_browser_btn.setEnabled(True)

        base_dir = result.output_path.parent if result.output_path else result.source_path.parent
        self._live_surface.set_html(result.html_content, base_dir=base_dir)
        self._split_html_surface.set_html(result.html_content, base_dir=base_dir)

        stats = result.stats
        self._pill_strategy.setText(f"Engine: {stats.strategy_used or '—'}")
        self._pill_time.setText(f"Time: {stats.duration_ms:.0f} ms")
        self._pill_pages.setText(f"Pages: {stats.page_count}")
        self._pill_words.setText(f"Words: {stats.word_count:,}")
        self._pill_images.setText(f"Images: {stats.image_count}")
        self._pill_size.setText(f"HTML: {stats.html_size_bytes / 1024:.1f} KB")

        procs = " → ".join(stats.processors_applied) if stats.processors_applied else "None"
        self._pipeline_summary.setText(f"Pipeline: {stats.strategy_used} → {procs}")

        # Keep UI smooth on giant base64 HTML files by guarding editor length
        if len(result.html_content) > _MAX_INLINE_SOURCE_CHARS:
            truncated = (
                result.html_content[:_MAX_INLINE_SOURCE_CHARS]
                + "\n\n<!-- Preview truncated for UI speed. Click 'Load Full Source' to view all bytes. -->"
            )
            self._source_editor.setPlainText(truncated)
            self._load_full_btn.setVisible(True)
        else:
            self._source_editor.setPlainText(result.html_content)
            self._load_full_btn.setVisible(False)
            self._full_source_loaded = True

    def display_pdf_page(
        self, job_id: str, page_index: int, png_bytes: bytes, error: str
    ) -> None:
        if self._current_job is None or self._current_job.job_id != job_id:
            return
        if page_index != self._current_pdf_page:
            return
        if error or not png_bytes:
            self._pdf_image_label.setText(f"Could not render page: {error}")
            return
        pixmap = QPixmap()
        if pixmap.loadFromData(png_bytes, "PNG"):
            self._pdf_image_label.setPixmap(pixmap)
            self._pdf_image_label.adjustSize()

    # ── Internal Handlers ─────────────────────────────────────────────────────

    def _on_viewport_clicked(self) -> None:
        btn = self.sender()
        if btn is None:
            return
        width = btn.property("vp_width")
        self._live_surface.set_viewport_width(width)

    def _on_tab_changed(self, index: int) -> None:
        if index == 1 and self._current_job is not None:
            self._request_current_pdf_page()

    def _step_pdf_page(self, delta: int) -> None:
        if self._current_job is None:
            return
        total = self._current_job.metadata.page_count
        if total <= 0:
            return
        new_page = max(0, min(total - 1, self._current_pdf_page + delta))
        if new_page != self._current_pdf_page:
            self._current_pdf_page = new_page
            self._update_page_controls()
            self._request_current_pdf_page()

    def _update_page_controls(self) -> None:
        total = self._current_job.metadata.page_count if self._current_job else 0
        current_display = (self._current_pdf_page + 1) if total > 0 else 0
        self._page_indicator.setText(f"Page {current_display} / {total}")
        self._prev_page_btn.setEnabled(self._current_pdf_page > 0)
        self._next_page_btn.setEnabled(total > 0 and self._current_pdf_page < total - 1)

    def _request_current_pdf_page(self) -> None:
        if self._current_job is None or self._current_job.metadata.page_count <= 0:
            return
        zoom = float(self._zoom_combo.currentData() or 1.35)
        self._pdf_image_label.setText("Rendering page...")
        self.pdf_page_requested.emit(
            self._current_job.job_id, self._current_pdf_page, zoom
        )

    def _load_full_source(self) -> None:
        if self._current_result is not None and not self._full_source_loaded:
            self._source_editor.setPlainText(self._current_result.html_content)
            self._full_source_loaded = True
            self._load_full_btn.setVisible(False)

    def _copy_source_to_clipboard(self) -> None:
        if self._current_result is not None:
            QApplication.clipboard().setText(self._current_result.html_content)

    def _open_in_browser(self) -> None:
        if self._current_result is None:
            return
        target = self._current_result.output_path
        if target is None or not target.exists():
            tmp_dir = Path(tempfile.gettempdir()) / "pdf2html_studio_preview"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            target = tmp_dir / f"{self._current_result.source_path.stem}_preview.html"
            target.write_text(self._current_result.html_content, encoding="utf-8")
            self._temp_preview_file = target
        webbrowser.open(target.as_uri())

    def _reset_metrics(self) -> None:
        self._pill_strategy.setText("Engine: —")
        self._pill_time.setText("Time: —")
        self._pill_pages.setText("Pages: —")
        self._pill_words.setText("Words: —")
        self._pill_images.setText("Images: —")
        self._pill_size.setText("HTML: —")
        self._pipeline_summary.setText("Applied pipeline: —")
