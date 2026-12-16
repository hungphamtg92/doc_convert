"""MainWindow assembling bidirectional PDF->HTML and HTML Folder->PDF workspaces."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from pdf2html import __app_name__, __version__
from pdf2html.presentation.viewmodels.html_to_pdf_viewmodel import HtmlToPdfViewModel
from pdf2html.presentation.viewmodels.main_viewmodel import MainViewModel
from .drop_zone import PdfQueuePanel
from .html_to_pdf_workspace import HtmlToPdfWorkspace
from .pipeline_panel import PipelineConfigPanel
from .plugin_dialog import PluginManagerDialog
from .preview_panel import LivePreviewPanel


class MainWindow(QMainWindow):
    """Top-level MVVM View with mode switcher: PDF -> HTML & HTML Folder -> Single PDF."""

    def __init__(
        self,
        viewmodel: MainViewModel,
        html_to_pdf_vm: HtmlToPdfViewModel,
    ) -> None:
        super().__init__()
        self._vm = viewmodel
        self._h2p_vm = html_to_pdf_vm

        self.setWindowTitle(f"{__app_name__} v{__version__}")
        self.resize(1460, 880)
        self.setMinimumSize(1040, 660)

        self._build_toolbar()
        self._build_body()
        self._build_statusbar()
        self._connect_viewmodels()

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main Toolbar", self)
        tb.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        mode_frame = QFrame(tb)
        mode_frame.setObjectName("modeBar")
        mode_layout = QHBoxLayout(mode_frame)
        mode_layout.setContentsMargins(3, 2, 3, 2)
        mode_layout.setSpacing(4)

        self._mode_group = QButtonGroup(self)
        self._btn_mode_p2h = QPushButton("PDF → HTML")
        self._btn_mode_p2h.setObjectName("modeButton")
        self._btn_mode_p2h.setCheckable(True)
        self._btn_mode_p2h.setChecked(True)
        self._btn_mode_p2h.clicked.connect(lambda: self.switch_mode(0))

        self._btn_mode_h2p = QPushButton("HTML Folder → PDF")
        self._btn_mode_h2p.setObjectName("modeButton")
        self._btn_mode_h2p.setCheckable(True)
        self._btn_mode_h2p.clicked.connect(lambda: self.switch_mode(1))

        self._mode_group.addButton(self._btn_mode_p2h, 0)
        self._mode_group.addButton(self._btn_mode_h2p, 1)
        mode_layout.addWidget(self._btn_mode_p2h)
        mode_layout.addWidget(self._btn_mode_h2p)
        tb.addWidget(mode_frame)

        tb.addSeparator()

        self._act_import_pdfs = QAction("Import PDFs", self)
        self._act_import_pdfs.setShortcut(QKeySequence.StandardKey.Open)
        self._act_import_pdfs.triggered.connect(self._handle_toolbar_import)
        tb.addAction(self._act_import_pdfs)

        self._act_import_html_folder = QAction("Import HTML Folder", self)
        self._act_import_html_folder.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self._act_import_html_folder.triggered.connect(self._handle_import_html_folder)
        tb.addAction(self._act_import_html_folder)

        tb.addSeparator()

        self._act_convert = QAction("Convert / Build", self)
        self._act_convert.setShortcut(QKeySequence("Ctrl+Return"))
        self._act_convert.triggered.connect(self._handle_primary_convert)
        tb.addAction(self._act_convert)

        self._act_convert_all = QAction("Convert All Queue", self)
        self._act_convert_all.setShortcut(QKeySequence("Ctrl+Shift+Return"))
        self._act_convert_all.triggered.connect(self._handle_convert_all)
        tb.addAction(self._act_convert_all)

        self._act_cancel = QAction("Cancel Active", self)
        self._act_cancel.setShortcut(QKeySequence("Escape"))
        self._act_cancel.triggered.connect(self._handle_cancel)
        tb.addAction(self._act_cancel)

        tb.addSeparator()

        self._act_export = QAction("Export HTML...", self)
        self._act_export.setShortcut(QKeySequence.StandardKey.Save)
        self._act_export.triggered.connect(self._handle_export_current)
        tb.addAction(self._act_export)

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

        self._stack = QStackedWidget(central)

        pdf_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._queue_panel = PdfQueuePanel(pdf_splitter)
        self._preview_panel = LivePreviewPanel(pdf_splitter)
        self._pipeline_panel = PipelineConfigPanel(
            self._vm.registry, self._vm.options, pdf_splitter
        )
        pdf_splitter.addWidget(self._queue_panel)
        pdf_splitter.addWidget(self._preview_panel)
        pdf_splitter.addWidget(self._pipeline_panel)
        pdf_splitter.setStretchFactor(0, 0)
        pdf_splitter.setStretchFactor(1, 1)
        pdf_splitter.setStretchFactor(2, 0)
        pdf_splitter.setSizes([290, 820, 310])
        self._stack.addWidget(pdf_splitter)

        self._html_to_pdf_workspace = HtmlToPdfWorkspace(self._h2p_vm, self._stack)
        self._stack.addWidget(self._html_to_pdf_workspace)

        root.addWidget(self._stack)
        self.setCentralWidget(central)

    def _build_statusbar(self) -> None:
        status = QStatusBar(self)
        self.setStatusBar(status)
        self._status_label = QLabel(
            "Ready — switch between PDF → HTML and HTML Folder → PDF above."
        )
        status.addWidget(self._status_label, 1)

        self._engine_badge = QLabel()
        self._engine_badge.setObjectName("mutedLabel")
        status.addPermanentWidget(self._engine_badge)
        self._refresh_engine_badge()

    def _connect_viewmodels(self) -> None:
        self._queue_panel.files_dropped.connect(self._vm.add_paths)
        self._queue_panel.job_selected.connect(self._vm.select_job)
        self._queue_panel.job_remove_requested.connect(self._vm.remove_job)
        self._queue_panel.clear_requested.connect(self._vm.clear_jobs)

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

        self._preview_panel.pdf_page_requested.connect(
            self._vm.request_pdf_page_preview
        )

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

        self._h2p_vm.status_message.connect(self._status_label.setText)

    def switch_mode(self, mode_index: int) -> None:
        self._stack.setCurrentIndex(mode_index)
        self._btn_mode_p2h.setChecked(mode_index == 0)
        self._btn_mode_h2p.setChecked(mode_index == 1)

        is_p2h = mode_index == 0
        self._act_convert_all.setVisible(is_p2h)
        self._act_export.setVisible(is_p2h)
        self._act_convert.setText("Convert Selected" if is_p2h else "Build Ordered PDF")

    def _handle_toolbar_import(self) -> None:
        if self._stack.currentIndex() == 0:
            self._queue_panel.open_file_dialog()
        else:
            self._html_to_pdf_workspace.open_folder_dialog()

    def _handle_import_html_folder(self) -> None:
        self.switch_mode(1)
        self._html_to_pdf_workspace.open_folder_dialog()

    def _handle_primary_convert(self) -> None:
        if self._stack.currentIndex() == 0:
            self._vm.convert_selected(auto_export=False)
        else:
            self._html_to_pdf_workspace._handle_build_pdf()

    def _handle_cancel(self) -> None:
        self._vm.cancel_all()
        self._h2p_vm.cancel_build()

    def _on_selection_changed(self, job) -> None:
        self._queue_panel.select_job(job.job_id if job else None)
        self._preview_panel.set_job(job)

    def _on_registry_updated(self) -> None:
        self._pipeline_panel.refresh_from_registry()
        self._html_to_pdf_workspace.refresh_from_registry()
        self._refresh_engine_badge()

    def _refresh_engine_badge(self) -> None:
        p2h_count = len(self._vm.registry.strategies.keys())
        h2p_count = len(self._vm.registry.html_to_pdf_strategies.keys())
        proc_count = len(self._vm.registry.processors.keys())
        pl_count = len(self._vm.plugin_manager.descriptors)
        self._engine_badge.setText(
            f"Workers: {self._vm.worker_count}  |  "
            f"PDF→HTML: {p2h_count}  |  HTML→PDF: {h2p_count}  |  "
            f"Processors: {proc_count}  |  Plugins: {pl_count}"
        )

    def _handle_export_current(self) -> None:
        job = self._vm.selected_job
        if job is None:
            QMessageBox.information(
                self, "No PDF Selected", "Import and select a PDF first."
            )
            return
        if job.result is None:
            QMessageBox.information(
                self,
                "Not Converted Yet",
                "Wait for conversion to finish before exporting.",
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
        self._h2p_vm.shutdown()
        self._vm.shutdown()
        super().closeEvent(event)
