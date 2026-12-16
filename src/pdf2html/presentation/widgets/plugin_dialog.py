"""Plugin Manager Dialog for inspecting, installing, and hot-reloading plugins."""

from __future__ import annotations

from pathlib import Path
import shutil

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pdf2html.presentation.viewmodels.main_viewmodel import MainViewModel


class PluginManagerDialog(QDialog):
    """Inspect loaded microkernel plugins and hot-load new .py plugins at runtime."""

    def __init__(
        self, viewmodel: MainViewModel, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._vm = viewmodel
        self.setWindowTitle("Plugin Manager — Unlimited Extensibility")
        self.resize(780, 440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        intro = QLabel(
            "Drop any Python file implementing <b>IPlugin</b> into the plugins folder "
            "to add custom PDF→HTML Strategies, HTML→PDF Engines, Post-Processors, or "
            "Exporters without modifying core code."
        )
        intro.setWordWrap(True)
        intro.setObjectName("mutedLabel")
        layout.addWidget(intro)

        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(
            ["Plugin", "Version", "Author", "Registered Components", "Status"]
        )
        header = self._tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self._tree, 1)

        btn_row = QHBoxLayout()
        install_btn = QPushButton("+ Install Plugin (.py)...")
        install_btn.setObjectName("primaryButton")
        install_btn.clicked.connect(self._install_plugin)
        btn_row.addWidget(install_btn)

        open_dir_btn = QPushButton("Open Plugins Folder")
        open_dir_btn.clicked.connect(self._open_plugins_folder)
        btn_row.addWidget(open_dir_btn)

        reload_btn = QPushButton("Hot-Reload All")
        reload_btn.clicked.connect(self._reload_plugins)
        btn_row.addWidget(reload_btn)

        btn_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        self._populate()

    def _populate(self) -> None:
        self._tree.clear()
        for desc in self._vm.plugin_manager.descriptors:
            comps: list[str] = []
            if desc.strategies:
                comps.append("PDF→HTML: " + ", ".join(desc.strategies))
            if desc.html_to_pdf_strategies:
                comps.append("HTML→PDF: " + ", ".join(desc.html_to_pdf_strategies))
            if desc.processors:
                comps.append("Processors: " + ", ".join(desc.processors))
            if desc.exporters:
                comps.append("Exporters: " + ", ".join(desc.exporters))
            status = "Active" if not desc.error else f"Error: {desc.error}"
            item = QTreeWidgetItem(
                [
                    desc.name,
                    desc.version,
                    desc.author,
                    " | ".join(comps) if comps else "—",
                    status,
                ]
            )
            item.setToolTip(0, f"{desc.description}\nSource: {desc.source_path}")
            self._tree.addTopLevelItem(item)

    def _install_plugin(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Plugin Python File", "", "Python Files (*.py)"
        )
        if not file_path:
            return
        dirs = self._vm.plugin_manager.plugin_dirs
        if not dirs:
            QMessageBox.warning(
                self, "No Plugin Directory", "No plugin directory configured."
            )
            return
        target_dir = dirs[0]
        target_dir.mkdir(parents=True, exist_ok=True)
        src = Path(file_path)
        dst = target_dir / src.name
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        self._vm.load_plugin_file(dst)
        self._populate()

    def _open_plugins_folder(self) -> None:
        dirs = self._vm.plugin_manager.plugin_dirs
        if dirs:
            dirs[0].mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(dirs[0])))

    def _reload_plugins(self) -> None:
        self._vm.reload_plugins()
        self._populate()
