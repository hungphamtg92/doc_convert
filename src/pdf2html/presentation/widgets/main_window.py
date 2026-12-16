"""MainWindow assembling the 3-pane MVVM Pdf2Html Studio desktop workspace."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from pdf2html import __app_name__, __version__
from pdf2html.presentation.viewmodels.main_viewmodel import MainViewModel
from .drop_zone import PdfQueuePanel
from .pipeline_panel import PipelineConfigPanel
from .plugin_dialog import PluginManagerDialog
from .preview_panel import LivePreviewPanel


class MainWindow(QMainWindow):
    """Top-level MVVM View binding Qt widgets cleanly to MainViewModel."""

    def __init__(self, viewmodel: MainViewModel) -> None:
        super().__init__()
        self._vm = viewmodel

        self.setWindowTitle(f"{__app_name__} v{__version__}")
        self.resize(1440, 860)
        self.setMinimumSize(1020, 640)

        self._build_toolbar()
        self._build_body()
        self._build_statusbar()
        self._connect_viewmodel()

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main Toolbar", self)
        tb.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        act_import = QAction("Import PDFs", self)
        act_import.setShortcut(QKeySequence.StandardKey.Open)
        act_import.triggered.connect(lambda: self._queue_panel.open_file_dialog())
        tb.addAction(act_import)

        act_convert = QAction("Convert Selected", self)
        act_convert.setShortcut(QKeySequence("Ctrl+Return"))
        act_convert.triggered.connect(lambda: self._vm.convert_selected(auto_export=False))
        tb.addAction(act_convert)

        act_convert_all = QAction("Convert All", self)
        act_convert_all.setShortcut(QKeySequence("Ctrl+Shift+Return"))
        act_convert_all.triggered.connect(self._handle_convert_all)
        tb.addAction(act_convert_all)

        act_cancel = QAction("Cancel Active", self)
        act_cancel.setShortcut(QKeySequence("Escape"))
        act_cancel.triggered.connect(self._vm.cancel_all)
        tb.addAction(act_cancel)

        tb.addSeparator()

        act_export = QAction("Export HTML...", self)
        act_export.setShortcut(QKeySequence.StandardKey.Save)
        act_export.triggered.connect(self._handle_export_current)
        tb.addAction(act_export)

        tb.addSeparator()

        act_plugins = QAction("Plugins", self)
        act_plugins.setShortcut(QKeySequence("Ctrl+P"))
        act_plugins.triggered.connect(self._open_plugin_dialog)
        tb.addAction(act_plugins)

    def _build_body(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal, central)

        self._queue_panel = PdfQueuePanel(splitter)
        self._preview_panel = LivePreviewPanel(splitter)
        self._pipeline_panel = PipelineConfigPanel(
            self._vm.registry, self._vm.options, splitter
        )

        splitter.addWidget(self._queue_panel)
        splitter.addWidget(self._preview_panel)
        splitter.addWidget(self._pipeline_panel)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([290, 820, 310])

        root.addWidget(splitter)
        self.setCentralWidget(central)

    def _build_statusbar(self) -> None:
        status = QStatusBar(self)
        self.setStatusBar(status)
        self._status_label = QLabel("Ready — drop PDF files to begin.")
        status.addWidget(self._status_label, 1)

        self._engine_badge = QLabel()
        self._engine_badge.setObjectName("mutedLabel")
        status.addPermanentWidget(self._engine_badge)
        self._refresh_engine_badge()

    def _connect_viewmodel(self) -> None:
        # Queue Panel -> ViewModel
        self._queue_panel.files_dropped.connect(self._vm.add_paths)
        self._queue_panel.job_selected.connect(self._vm.select_job)
        self._queue_panel.job_remove_requested.connect(self._vm.remove_job)
        self._queue_panel.clear_requested.connect(self._vm.clear_jobs)

        # Pipeline Panel -> ViewModel
        self._pipeline_panel.strategy_changed.connect(
            lambda key: self._vm.update_options(strategy_key=key)
        )
        self._pipeline_panel.theme_changed.connect(
            lambda theme: self._vm.update_options(theme=theme)
        )
        self._pipeline_panel.processors_changed.connect(
            self._vm.set_enabled_processors
        )
        self._pipeline_panel.option_toggled.connect(
            lambda name, val: self._vm.update_options(**{name: val})
        )
        self._pipeline_panel.auto_preview_toggled.connect(self._vm.set_auto_preview)
        self._pipeline_panel.output_dir_changed.connect(self._vm.set_output_dir)
        self._pipeline_panel.export_current_requested.connect(
            self._handle_export_current
        )
        self._pipeline_panel.convert_all_requested.connect(self._handle_convert_all)

        # Preview Panel -> ViewModel
        self._preview_panel.pdf_page_requested.connect(
            self._vm.request_pdf_page_preview
        )

        # ViewModel -> Views
        self._vm.job_added.connect(self._queue_panel.add_job)
        self._vm.job_updated.connect(self._queue_panel.update_job)
        self._vm.job_removed.connect(self._queue_panel.remove_job)
        self._vm.selection_changed.connect(self._on_selection_changed)
        self._vm.preview_ready.connect(
            lambda _jid, result: self._preview_panel.display_result(result)
        )
        self._vm.pdf_page_rendered.connect(self._preview_panel.display_pdf_page)
        self._vm.registry_updated.connect(self._on_registry_updated)
        self._vm.status_message.connect(self._status_label.setText)
        self._vm.export_failed.connect(
            lambda err: QMessageBox.warning(self, "Export Failed", err)
        )

    # ── UI Action Handlers ────────────────────────────────────────────────────

    def _on_selection_changed(self, job) -> None:
        self._queue_panel.select_job(job.job_id if job else None)
        self._preview_panel.set_job(job)

    def _on_registry_updated(self) -> None:
        self._pipeline_panel.refresh_from_registry()
        self._refresh_engine_badge()

    def _refresh_engine_badge(self) -> None:
        s_count = len(self._vm.registry.strategies.keys())
        p_count = len(self._vm.registry.processors.keys())
        pl_count = len(self._vm.plugin_manager.descriptors)
        self._engine_badge.setText(
            f"Workers: {self._vm.worker_count}  |  "
            f"Strategies: {s_count}  |  Processors: {p_count}  |  Plugins: {pl_count}"
        )

    def _handle_export_current(self) -> None:
        job = self._vm.selected_job
        if job is None:
            QMessageBox.information(self, "No PDF Selected", "Import and select a PDF first.")
            return
        if job.result is None:
            QMessageBox.information(
                self, "Not Converted Yet", "Wait for conversion to finish before exporting."
            )
            return
        default_dir = self._vm.options.output_dir or job.source_path.parent
        default_path = default_dir / f"{job.source_path.stem}.html"
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Export HTML File",
            str(default_path),
            "HTML Document (*.html *.htm)",
        )
        if target:
            self._vm.export_selected(Path(target))

    def _handle_convert_all(self) -> None:
        if not self._vm.jobs:
            QMessageBox.information(self, "Empty Queue", "Import PDF files first.")
            return
        if self._vm.options.output_dir is None:
            folder = QFileDialog.getExistingDirectory(
                self, "Choose Output Directory for Batch HTML Export"
            )
            if not folder:
                return
            self._pipeline_panel.set_output_dir(Path(folder))
        self._vm.convert_all(auto_export=True)

    def _open_plugin_dialog(self) -> None:
        dlg = PluginManagerDialog(self._vm, self)
        dlg.exec()

    def closeEvent(self, event) -> None:
        self._vm.shutdown()
        super().closeEvent(event)
