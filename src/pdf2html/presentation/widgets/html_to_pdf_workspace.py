"""3-Pane Workspace for importing an HTML folder, centralizing, ordering, and compiling to one PDF."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pdf2html.domain.models import (
    HtmlSortMode,
    HtmlSourceItem,
    HtmlToPdfResult,
    PageOrientation,
    PageSizePreset,
)
from pdf2html.presentation.viewmodels.html_to_pdf_viewmodel import HtmlToPdfViewModel
from .preview_panel import HtmlRenderSurface


def _format_kb(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


class _ReorderableHtmlList(QListWidget):
    """QListWidget supporting drag-and-drop internal reordering with a clean signal."""

    order_dragged = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def dropEvent(self, event: QDropEvent) -> None:
        super().dropEvent(event)
        ordered_ids: list[str] = []
        for idx in range(self.count()):
            item = self.item(idx)
            iid = item.data(Qt.ItemDataRole.UserRole)
            if iid:
                ordered_ids.append(str(iid))
        self.order_dragged.emit(ordered_ids)


class HtmlToPdfWorkspace(QWidget):
    """Complete MVVM Workspace: Import HTML Folder -> Order & Centralize -> Compile Single PDF."""

    def __init__(
        self,
        viewmodel: HtmlToPdfViewModel,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._vm = viewmodel
        self.setAcceptDrops(True)

        self._current_pdf_page = 0
        self._total_pdf_pages = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._left_panel = self._build_left_queue()
        self._center_panel = self._build_center_preview()
        self._right_panel = self._build_right_config()

        splitter.addWidget(self._left_panel)
        splitter.addWidget(self._center_panel)
        splitter.addWidget(self._right_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([320, 780, 320])
        root.addWidget(splitter)

        self._connect_viewmodel()
        self.refresh_from_registry()

    def _build_left_queue(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panelCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("HTML COLLECTION ORDER")
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch()
        self._count_label = QLabel("0 files")
        self._count_label.setObjectName("mutedLabel")
        header.addWidget(self._count_label)
        layout.addLayout(header)

        import_row = QHBoxLayout()
        import_row.setSpacing(6)
        btn_folder = QPushButton("+ HTML Folder")
        btn_folder.setObjectName("primaryButton")
        btn_folder.clicked.connect(self.open_folder_dialog)
        import_row.addWidget(btn_folder, 1)

        btn_files = QPushButton("+ Files")
        btn_files.clicked.connect(self.open_files_dialog)
        import_row.addWidget(btn_files)

        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(self._vm.clear_items)
        import_row.addWidget(btn_clear)
        layout.addLayout(import_row)

        self._chk_recursive = QCheckBox("Scan subfolders recursively")
        self._chk_recursive.setChecked(self._vm.options.recursive_scan)
        self._chk_recursive.toggled.connect(
            lambda v: self._vm.update_options(recursive_scan=v)
        )
        layout.addWidget(self._chk_recursive)

        sort_row = QHBoxLayout()
        sort_row.setSpacing(6)
        sort_lbl = QLabel("Sort:")
        sort_lbl.setObjectName("mutedLabel")
        sort_row.addWidget(sort_lbl)

        self._sort_combo = QComboBox()
        for label, mode in (
            ("Natural Order (1, 2, 10)", HtmlSortMode.NATURAL),
            ("Filename A → Z", HtmlSortMode.NAME_ASC),
            ("Filename Z → A", HtmlSortMode.NAME_DESC),
            ("Oldest Modified First", HtmlSortMode.MODIFIED_ASC),
            ("Newest Modified First", HtmlSortMode.MODIFIED_DESC),
            ("Manual Drag Order", HtmlSortMode.MANUAL),
        ):
            self._sort_combo.addItem(label, mode)
        self._sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        sort_row.addWidget(self._sort_combo, 1)
        layout.addLayout(sort_row)

        order_bar = QHBoxLayout()
        order_bar.setSpacing(4)
        for text, tip, handler in (
            ("⤒ Top", "Move selected HTML to first", lambda: self._move_selected_edge(True)),
            ("▲ Up", "Move selected HTML up", lambda: self._move_selected(-1)),
            ("▼ Down", "Move selected HTML down", lambda: self._move_selected(1)),
            ("⤓ End", "Move selected HTML to last", lambda: self._move_selected_edge(False)),
            ("Remove", "Remove selected HTML", self._remove_selected),
        ):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.setStyleSheet("padding: 4px 7px; font-size: 11.5px;")
            btn.clicked.connect(handler)
            order_bar.addWidget(btn)
        layout.addLayout(order_bar)

        self._drop_hint = QLabel(
            "Drop an HTML folder or .html files here • Drag rows to reorder"
        )
        self._drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop_hint.setWordWrap(True)
        self._drop_hint.setStyleSheet(
            "border: 1.5px dashed #334155; border-radius: 8px; "
            "padding: 9px; color: #94a3b8; background: #0c1425; font-size: 11.5px;"
        )
        layout.addWidget(self._drop_hint)

        self._html_list = _ReorderableHtmlList()
        self._html_list.currentItemChanged.connect(self._on_row_selected)
        self._html_list.itemChanged.connect(self._on_item_check_toggled)
        self._html_list.order_dragged.connect(self._vm.reorder_by_ids)
        layout.addWidget(self._html_list, 1)
        return card

    def _build_center_preview(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panelCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("CENTRALIZED PREVIEW & OUTPUT PDF")
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch()

        self._open_pdf_btn = QPushButton("Open PDF")
        self._open_pdf_btn.setEnabled(False)
        self._open_pdf_btn.clicked.connect(self._open_output_pdf)
        header.addWidget(self._open_pdf_btn)

        self._reveal_pdf_btn = QPushButton("Show Folder")
        self._reveal_pdf_btn.setEnabled(False)
        self._reveal_pdf_btn.clicked.connect(self._reveal_output_folder)
        header.addWidget(self._reveal_pdf_btn)
        layout.addLayout(header)

        metrics = QHBoxLayout()
        metrics.setSpacing(6)
        self._pill_files = QLabel("HTML Files: 0")
        self._pill_pages = QLabel("PDF Pages: —")
        self._pill_size = QLabel("PDF Size: —")
        self._pill_time = QLabel("Build Time: —")
        for pill in (
            self._pill_files,
            self._pill_pages,
            self._pill_size,
            self._pill_time,
        ):
            pill.setObjectName("metricPill")
            metrics.addWidget(pill)
        metrics.addStretch()
        layout.addLayout(metrics)

        self._tabs = QTabWidget()
        self._tabs.currentChanged.connect(self._on_preview_tab_changed)

        self._single_html_surface = HtmlRenderSurface()
        self._single_html_surface.show_placeholder(
            "Import a folder of HTML files to inspect them in exact order and compile into one PDF."
        )
        self._tabs.addTab(self._single_html_surface, "Selected HTML")

        central_wrap = QWidget()
        central_layout = QVBoxLayout(central_wrap)
        central_layout.setContentsMargins(6, 6, 6, 6)
        central_layout.setSpacing(6)

        cbar = QHBoxLayout()
        cbar_lbl = QLabel(
            "Previewing all checked HTML files in their exact centralized sequence."
        )
        cbar_lbl.setObjectName("mutedLabel")
        cbar.addWidget(cbar_lbl, 1)
        refresh_central_btn = QPushButton("Refresh Order Preview")
        refresh_central_btn.clicked.connect(self._refresh_centralized_preview)
        cbar.addWidget(refresh_central_btn)
        central_layout.addLayout(cbar)

        self._centralized_surface = HtmlRenderSurface()
        self._centralized_surface.show_placeholder(
            "Import HTML files to preview the centralized sequence."
        )
        central_layout.addWidget(self._centralized_surface, 1)
        self._tabs.addTab(central_wrap, "Centralized Sequence")

        pdf_wrap = QWidget()
        pdf_layout = QVBoxLayout(pdf_wrap)
        pdf_layout.setContentsMargins(6, 6, 6, 6)
        pdf_layout.setSpacing(6)

        pdf_bar = QHBoxLayout()
        self._prev_pdf_btn = QPushButton("◀ Prev")
        self._prev_pdf_btn.clicked.connect(lambda: self._step_pdf_page(-1))
        pdf_bar.addWidget(self._prev_pdf_btn)

        self._pdf_page_label = QLabel("Page 0 / 0")
        self._pdf_page_label.setObjectName("mutedLabel")
        pdf_bar.addWidget(self._pdf_page_label)

        self._next_pdf_btn = QPushButton("Next ▶")
        self._next_pdf_btn.clicked.connect(lambda: self._step_pdf_page(1))
        pdf_bar.addWidget(self._next_pdf_btn)

        pdf_bar.addSpacing(10)
        pdf_bar.addWidget(QLabel("Jump:"))
        self._bookmark_combo = QComboBox()
        self._bookmark_combo.setMinimumWidth(180)
        self._bookmark_combo.currentIndexChanged.connect(self._on_bookmark_jump)
        pdf_bar.addWidget(self._bookmark_combo)

        pdf_bar.addSpacing(8)
        pdf_bar.addWidget(QLabel("Zoom:"))
        self._pdf_zoom_combo = QComboBox()
        for lbl, z in (("75%", 1.0), ("100%", 1.35), ("125%", 1.7), ("150%", 2.1)):
            self._pdf_zoom_combo.addItem(lbl, z)
        self._pdf_zoom_combo.setCurrentIndex(1)
        self._pdf_zoom_combo.currentIndexChanged.connect(
            lambda _: self._request_current_pdf_page()
        )
        pdf_bar.addWidget(self._pdf_zoom_combo)
        pdf_bar.addStretch()
        pdf_layout.addLayout(pdf_bar)

        self._pdf_scroll = QScrollArea()
        self._pdf_scroll.setWidgetResizable(True)
        self._pdf_scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pdf_image_label = QLabel(
            "Click 'Build Ordered PDF' on the right panel to generate and preview your unified PDF."
        )
        self._pdf_image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pdf_image_label.setStyleSheet("padding: 18px; color: #94a3b8;")
        self._pdf_scroll.setWidget(self._pdf_image_label)
        pdf_layout.addWidget(self._pdf_scroll, 1)
        self._tabs.addTab(pdf_wrap, "Output PDF Preview")

        layout.addWidget(self._tabs, 1)
        return card

    def _build_right_config(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panelCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        eng_title = QLabel("HTML → PDF ENGINE")
        eng_title.setObjectName("sectionTitle")
        layout.addWidget(eng_title)

        self._engine_combo = QComboBox()
        self._engine_combo.currentIndexChanged.connect(self._on_engine_changed)
        layout.addWidget(self._engine_combo)

        self._engine_desc = QLabel("")
        self._engine_desc.setObjectName("mutedLabel")
        self._engine_desc.setWordWrap(True)
        layout.addWidget(self._engine_desc)

        meta_title = QLabel("DOCUMENT & PAGE SETUP")
        meta_title.setObjectName("sectionTitle")
        layout.addWidget(meta_title)

        self._title_edit = QLineEdit(self._vm.options.document_title)
        self._title_edit.setPlaceholderText("PDF Document Title...")
        self._title_edit.textChanged.connect(
            lambda t: self._vm.update_options(document_title=t)
        )
        layout.addWidget(self._title_edit)

        size_row = QHBoxLayout()
        self._size_combo = QComboBox()
        for preset in PageSizePreset:
            self._size_combo.addItem(preset.value, preset)
        self._size_combo.currentIndexChanged.connect(
            lambda _: self._vm.update_options(page_size=self._size_combo.currentData())
        )
        size_row.addWidget(self._size_combo, 1)

        self._orient_combo = QComboBox()
        self._orient_combo.addItem("Portrait", PageOrientation.PORTRAIT)
        self._orient_combo.addItem("Landscape", PageOrientation.LANDSCAPE)
        self._orient_combo.currentIndexChanged.connect(
            lambda _: self._vm.update_options(
                orientation=self._orient_combo.currentData()
            )
        )
        size_row.addWidget(self._orient_combo, 1)
        layout.addLayout(size_row)

        margin_row = QHBoxLayout()
        margin_row.addWidget(QLabel("Margins (mm):"))
        self._margin_spin = QDoubleSpinBox()
        self._margin_spin.setRange(2.0, 40.0)
        self._margin_spin.setSingleStep(2.0)
        self._margin_spin.setValue(self._vm.options.margin_mm)
        self._margin_spin.valueChanged.connect(
            lambda v: self._vm.update_options(margin_mm=float(v))
        )
        margin_row.addWidget(self._margin_spin)
        layout.addLayout(margin_row)

        opt_title = QLabel("CENTRALIZATION OPTIONS")
        opt_title.setObjectName("sectionTitle")
        layout.addWidget(opt_title)

        self._chk_page_break = QCheckBox("Start each HTML file on a new PDF page")
        self._chk_page_break.setChecked(self._vm.options.page_break_between_files)
        self._chk_page_break.toggled.connect(
            lambda v: self._vm.update_options(page_break_between_files=v)
        )
        layout.addWidget(self._chk_page_break)

        self._chk_bookmarks = QCheckBox("Generate PDF Bookmarks (TOC Outline)")
        self._chk_bookmarks.setChecked(self._vm.options.add_bookmarks)
        self._chk_bookmarks.toggled.connect(
            lambda v: self._vm.update_options(add_bookmarks=v)
        )
        layout.addWidget(self._chk_bookmarks)

        self._chk_cover = QCheckBox("Add Cover Page with Document Index")
        self._chk_cover.setChecked(self._vm.options.include_cover_page)
        self._chk_cover.toggled.connect(
            lambda v: self._vm.update_options(include_cover_page=v)
        )
        layout.addWidget(self._chk_cover)

        self._chk_page_nums = QCheckBox("Stamp Page Numbers (Page X / Y)")
        self._chk_page_nums.setChecked(self._vm.options.add_page_numbers)
        self._chk_page_nums.toggled.connect(
            lambda v: self._vm.update_options(add_page_numbers=v)
        )
        layout.addWidget(self._chk_page_nums)

        self._chk_save_html = QCheckBox("Also export centralized .html bundle")
        self._chk_save_html.setChecked(self._vm.options.save_centralized_html)
        self._chk_save_html.toggled.connect(
            lambda v: self._vm.update_options(save_centralized_html=v)
        )
        layout.addWidget(self._chk_save_html)

        out_title = QLabel("OUTPUT PDF FILE")
        out_title.setObjectName("sectionTitle")
        layout.addWidget(out_title)

        out_row = QHBoxLayout()
        self._out_pdf_edit = QLineEdit()
        self._out_pdf_edit.setPlaceholderText("Choose output .pdf path...")
        self._out_pdf_edit.setReadOnly(True)
        out_row.addWidget(self._out_pdf_edit, 1)

        browse_out_btn = QPushButton("Save As")
        browse_out_btn.clicked.connect(self._browse_output_pdf)
        out_row.addWidget(browse_out_btn)
        layout.addLayout(out_row)

        self._build_btn = QPushButton("Build Ordered PDF")
        self._build_btn.setObjectName("primaryButton")
        self._build_btn.clicked.connect(self._handle_build_pdf)
        layout.addWidget(self._build_btn)

        self._cancel_btn = QPushButton("Cancel Build")
        self._cancel_btn.setObjectName("dangerButton")
        self._cancel_btn.setVisible(False)
        self._cancel_btn.clicked.connect(self._vm.cancel_build)
        layout.addWidget(self._cancel_btn)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setVisible(False)
        layout.addWidget(self._progress_bar)

        self._progress_label = QLabel("")
        self._progress_label.setObjectName("mutedLabel")
        self._progress_label.setWordWrap(True)
        layout.addWidget(self._progress_label)

        layout.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)
        return card

    def _connect_viewmodel(self) -> None:
        self._vm.items_changed.connect(self._on_items_changed)
        self._vm.selected_item_changed.connect(self._on_selected_item_changed)
        self._vm.build_started.connect(self._on_build_started)
        self._vm.build_progress.connect(self._on_build_progress)
        self._vm.build_completed.connect(self._on_build_completed)
        self._vm.build_failed.connect(self._on_build_failed)
        self._vm.build_cancelled.connect(self._on_build_cancelled)
        self._vm.pdf_page_rendered.connect(self._on_pdf_page_rendered)
        self._vm.registry_updated.connect(self.refresh_from_registry)

    def refresh_from_registry(self) -> None:
        current_key = self._engine_combo.currentData() or self._vm.options.strategy_key
        self._engine_combo.blockSignals(True)
        self._engine_combo.clear()
        selected_idx = 0
        for idx, strategy in enumerate(self._vm.registry.html_to_pdf_strategies.all()):
            meta = strategy.metadata
            self._engine_combo.addItem(meta.name, meta.key)
            if meta.key == current_key:
                selected_idx = idx
        self._engine_combo.setCurrentIndex(selected_idx)
        self._engine_combo.blockSignals(False)
        self._on_engine_changed()

    def open_folder_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Import Folder Containing HTML Files"
        )
        if folder:
            self._vm.import_paths([Path(folder)])

    def open_files_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Import HTML Files",
            "",
            "HTML Documents (*.html *.htm);;All Files (*)",
        )
        if files:
            self._vm.import_paths([Path(f) for f in files])

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._drop_hint.setStyleSheet(
                "border: 1.5px dashed #3b82f6; border-radius: 8px; "
                "padding: 9px; color: #93c5fd; background: #172554; font-size: 11.5px;"
            )
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._drop_hint.setStyleSheet(
            "border: 1.5px dashed #334155; border-radius: 8px; "
            "padding: 9px; color: #94a3b8; background: #0c1425; font-size: 11.5px;"
        )
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_hint.setStyleSheet(
            "border: 1.5px dashed #334155; border-radius: 8px; "
            "padding: 9px; color: #94a3b8; background: #0c1425; font-size: 11.5px;"
        )
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if paths:
            self._vm.import_paths(paths)
            event.acceptProposedAction()

    def _on_items_changed(self, items: list[HtmlSourceItem]) -> None:
        selected_id = self._vm.selected_item.item_id if self._vm.selected_item else None
        self._html_list.blockSignals(True)
        self._html_list.clear()
        selected_row = -1
        for idx, item in enumerate(items, start=1):
            label = f"#{idx:02d}  {item.display_title}  [{item.relative_path or item.filename}] ({_format_kb(item.file_size_bytes)})"
            row_item = QListWidgetItem(label)
            row_item.setData(Qt.ItemDataRole.UserRole, item.item_id)
            row_item.setToolTip(str(item.source_path))
            row_item.setFlags(
                row_item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
            row_item.setCheckState(
                Qt.CheckState.Checked if item.included else Qt.CheckState.Unchecked
            )
            self._html_list.addItem(row_item)
            if item.item_id == selected_id:
                selected_row = idx - 1
        if selected_row >= 0:
            self._html_list.setCurrentRow(selected_row)
        self._html_list.blockSignals(False)

        for i in range(self._sort_combo.count()):
            if self._sort_combo.itemData(i) == self._vm.options.sort_mode:
                self._sort_combo.blockSignals(True)
                self._sort_combo.setCurrentIndex(i)
                self._sort_combo.blockSignals(False)
                break

        if (
            self._vm.options.document_title
            and self._title_edit.text() != self._vm.options.document_title
        ):
            self._title_edit.blockSignals(True)
            self._title_edit.setText(self._vm.options.document_title)
            self._title_edit.blockSignals(False)
        if self._vm.options.output_pdf_path is not None:
            self._out_pdf_edit.setText(str(self._vm.options.output_pdf_path))

        n = len(items)
        checked = len(self._vm.included_items)
        self._count_label.setText(f"{checked}/{n} active")
        self._pill_files.setText(f"HTML Files: {checked}")

        if self._tabs.currentIndex() == 1:
            self._refresh_centralized_preview()

    def _on_selected_item_changed(self, item: HtmlSourceItem | None) -> None:
        if item is None:
            self._single_html_surface.show_placeholder(
                "Select an HTML file on the left to preview it."
            )
            return
        self._single_html_surface.load_file(item.source_path)

    def _on_row_selected(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        iid = current.data(Qt.ItemDataRole.UserRole)
        if iid:
            self._vm.select_item(str(iid))

    def _on_item_check_toggled(self, item: QListWidgetItem) -> None:
        iid = item.data(Qt.ItemDataRole.UserRole)
        if iid:
            self._vm.set_item_included(
                str(iid), item.checkState() == Qt.CheckState.Checked
            )
            n = len(self._vm.items)
            checked = len(self._vm.included_items)
            self._count_label.setText(f"{checked}/{n} active")
            self._pill_files.setText(f"HTML Files: {checked}")

    def _on_sort_changed(self, _index: int) -> None:
        mode = self._sort_combo.currentData()
        if isinstance(mode, HtmlSortMode):
            self._vm.set_sort_mode(mode)

    def _selected_item_id(self) -> str | None:
        curr = self._html_list.currentItem()
        if curr is None:
            return None
        iid = curr.data(Qt.ItemDataRole.UserRole)
        return str(iid) if iid else None

    def _move_selected(self, delta: int) -> None:
        iid = self._selected_item_id()
        if iid:
            self._vm.move_item(iid, delta)

    def _move_selected_edge(self, to_top: bool) -> None:
        iid = self._selected_item_id()
        if iid:
            self._vm.move_item_to_edge(iid, to_top=to_top)

    def _remove_selected(self) -> None:
        iid = self._selected_item_id()
        if iid:
            self._vm.remove_item(iid)

    def _on_engine_changed(self, *_args) -> None:
        key = self._engine_combo.currentData()
        if key and self._vm.registry.html_to_pdf_strategies.has(str(key)):
            meta = self._vm.registry.html_to_pdf_strategies.get(str(key)).metadata
            self._engine_desc.setText(f"{meta.description} (v{meta.version})")
            self._vm.update_options(strategy_key=str(key))
        else:
            self._engine_desc.setText("")

    def _on_preview_tab_changed(self, index: int) -> None:
        if index == 1:
            self._refresh_centralized_preview()
        elif index == 2 and self._total_pdf_pages > 0:
            self._request_current_pdf_page()

    def _refresh_centralized_preview(self) -> None:
        combined = self._vm.build_centralized_preview_html()
        if not combined:
            self._centralized_surface.show_placeholder(
                "Import and check HTML files to inspect the centralized sequence."
            )
            return
        self._centralized_surface.set_html(combined)

    def _browse_output_pdf(self) -> None:
        default_path = (
            str(self._vm.options.output_pdf_path)
            if self._vm.options.output_pdf_path
            else "compiled_output.pdf"
        )
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "Save Ordered PDF As",
            default_path,
            "PDF Document (*.pdf)",
        )
        if chosen:
            path = Path(chosen)
            if path.suffix.lower() != ".pdf":
                path = path.with_suffix(".pdf")
            self._vm.update_options(output_pdf_path=path)
            self._out_pdf_edit.setText(str(path))

    def _handle_build_pdf(self) -> None:
        if not self._vm.included_items:
            QMessageBox.information(
                self, "No HTML Files", "Import a folder of HTML files first."
            )
            return
        if self._vm.options.output_pdf_path is None:
            self._browse_output_pdf()
            if self._vm.options.output_pdf_path is None:
                return
        self._vm.build_pdf(self._vm.options.output_pdf_path)

    def _on_build_started(self, file_count: int, output_path: str) -> None:
        self._build_btn.setEnabled(False)
        self._cancel_btn.setVisible(True)
        self._progress_bar.setVisible(True)
        self._progress_bar.setValue(3)
        self._progress_label.setText(
            f"Compiling {file_count} HTML file(s) → {Path(output_path).name}..."
        )

    def _on_build_progress(self, fraction: float, message: str) -> None:
        self._progress_bar.setValue(int(round(fraction * 100)))
        self._progress_label.setText(message)

    def _on_build_completed(self, result: HtmlToPdfResult) -> None:
        self._build_btn.setEnabled(True)
        self._cancel_btn.setVisible(False)
        self._progress_bar.setValue(100)
        self._progress_label.setText(
            f"Saved {result.output_pdf_path.name} ({result.total_pages} pages, {result.duration_ms:.0f} ms)"
        )

        self._pill_pages.setText(f"PDF Pages: {result.total_pages}")
        self._pill_size.setText(f"PDF Size: {_format_kb(result.pdf_size_bytes)}")
        self._pill_time.setText(f"Build Time: {result.duration_ms:.0f} ms")
        self._open_pdf_btn.setEnabled(True)
        self._reveal_pdf_btn.setEnabled(True)

        self._total_pdf_pages = result.total_pages
        self._current_pdf_page = 0
        self._bookmark_combo.blockSignals(True)
        self._bookmark_combo.clear()
        for _level, title, page_num in result.bookmarks:
            self._bookmark_combo.addItem(f"p.{page_num} — {title}", page_num - 1)
        self._bookmark_combo.blockSignals(False)

        self._update_pdf_nav_controls()
        self._tabs.setCurrentIndex(2)
        self._request_current_pdf_page()

    def _on_build_failed(self, error: str) -> None:
        self._build_btn.setEnabled(True)
        self._cancel_btn.setVisible(False)
        self._progress_bar.setVisible(False)
        self._progress_label.setText(f"Error: {error}")
        QMessageBox.warning(self, "PDF Compilation Failed", error)

    def _on_build_cancelled(self) -> None:
        self._build_btn.setEnabled(True)
        self._cancel_btn.setVisible(False)
        self._progress_bar.setVisible(False)
        self._progress_label.setText("Cancelled.")

    def _step_pdf_page(self, delta: int) -> None:
        if self._total_pdf_pages <= 0:
            return
        new_page = max(
            0, min(self._total_pdf_pages - 1, self._current_pdf_page + delta)
        )
        if new_page != self._current_pdf_page:
            self._current_pdf_page = new_page
            self._update_pdf_nav_controls()
            self._request_current_pdf_page()

    def _on_bookmark_jump(self, _index: int) -> None:
        page_idx = self._bookmark_combo.currentData()
        if page_idx is not None and 0 <= int(page_idx) < self._total_pdf_pages:
            self._current_pdf_page = int(page_idx)
            self._update_pdf_nav_controls()
            self._request_current_pdf_page()

    def _update_pdf_nav_controls(self) -> None:
        curr = (self._current_pdf_page + 1) if self._total_pdf_pages > 0 else 0
        self._pdf_page_label.setText(f"Page {curr} / {self._total_pdf_pages}")
        self._prev_pdf_btn.setEnabled(self._current_pdf_page > 0)
        self._next_pdf_btn.setEnabled(
            self._total_pdf_pages > 0
            and self._current_pdf_page < self._total_pdf_pages - 1
        )

    def _request_current_pdf_page(self) -> None:
        if self._total_pdf_pages <= 0:
            return
        zoom = float(self._pdf_zoom_combo.currentData() or 1.35)
        self._pdf_image_label.setText("Rendering PDF page...")
        self._vm.request_output_pdf_page(self._current_pdf_page, zoom=zoom)

    def _on_pdf_page_rendered(
        self, page_index: int, png_bytes: bytes, error: str
    ) -> None:
        if page_index != self._current_pdf_page:
            return
        if error or not png_bytes:
            self._pdf_image_label.setText(f"Could not render PDF page: {error}")
            return
        pixmap = QPixmap()
        if pixmap.loadFromData(png_bytes, "PNG"):
            self._pdf_image_label.setPixmap(pixmap)
            self._pdf_image_label.adjustSize()

    def _open_output_pdf(self) -> None:
        res = self._vm.last_result
        if res and res.output_pdf_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(res.output_pdf_path)))

    def _reveal_output_folder(self) -> None:
        res = self._vm.last_result
        if res and res.output_pdf_path.parent.exists():
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(res.output_pdf_path.parent))
            )
