"""Drag-and-drop PDF Import & Parallel Batch Queue Panel."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdf2html.domain.models import ConversionJob, JobStatus

_STATUS_COLORS: dict[JobStatus, str] = {
    JobStatus.PENDING: "#94a3b8",
    JobStatus.LOADING: "#60a5fa",
    JobStatus.CONVERTING: "#38bdf8",
    JobStatus.COMPLETED: "#4ade80",
    JobStatus.FAILED: "#f87171",
    JobStatus.CANCELLED: "#fbbf24",
}


def _format_bytes(size: int) -> str:
    if size <= 0:
        return "—"
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


class _JobItemWidget(QWidget):
    """Compact high-DPI card rendered inside the PDF queue list."""

    remove_clicked = Signal(str)

    def __init__(self, job: ConversionJob, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._job_id = job.job_id
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(6)
        self._name_label = QLabel(job.filename)
        self._name_label.setStyleSheet("font-weight: 600; color: #f8fafc;")
        self._name_label.setToolTip(str(job.source_path))
        top.addWidget(self._name_label, 1)

        self._remove_btn = QPushButton("×")
        self._remove_btn.setFixedSize(22, 22)
        self._remove_btn.setToolTip("Remove from queue")
        self._remove_btn.setStyleSheet(
            "QPushButton { padding: 0; border-radius: 11px; font-size: 14px; "
            "background: transparent; border: none; color: #94a3b8; } "
            "QPushButton:hover { background: #334155; color: #f87171; }"
        )
        self._remove_btn.clicked.connect(lambda: self.remove_clicked.emit(self._job_id))
        top.addWidget(self._remove_btn)
        layout.addLayout(top)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        self._meta_label = QLabel("Loading...")
        self._meta_label.setObjectName("mutedLabel")
        meta_row.addWidget(self._meta_label, 1)

        self._status_label = QLabel(job.status_message)
        self._status_label.setStyleSheet("font-size: 11.5px; font-weight: 600;")
        meta_row.addWidget(self._status_label)
        layout.addLayout(meta_row)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(5)
        layout.addWidget(self._progress)

        self.update_from_job(job)

    def update_from_job(self, job: ConversionJob) -> None:
        pages = f"{job.metadata.page_count}p" if job.metadata.page_count else "…"
        size = _format_bytes(job.metadata.file_size_bytes)
        self._meta_label.setText(f"{pages} • {size}")

        color = _STATUS_COLORS.get(job.status, "#94a3b8")
        self._status_label.setText(job.status_message)
        self._status_label.setStyleSheet(
            f"font-size: 11.5px; font-weight: 600; color: {color};"
        )
        if job.error_message:
            self._status_label.setToolTip(job.error_message)

        pct = int(round(job.progress * 100))
        self._progress.setValue(pct)
        self._progress.setVisible(
            job.status in (JobStatus.CONVERTING, JobStatus.COMPLETED)
        )


class PdfQueuePanel(QFrame):
    """Left panel supporting Drag & Drop PDFs/folders and live job progress."""

    files_dropped = Signal(list)  # list[Path]
    job_selected = Signal(str)
    job_remove_requested = Signal(str)
    clear_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panelCard")
        self.setAcceptDrops(True)

        self._items: dict[str, QListWidgetItem] = {}
        self._widgets: dict[str, _JobItemWidget] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("PDF QUEUE")
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch()

        self._count_badge = QLabel("0 files")
        self._count_badge.setObjectName("mutedLabel")
        header.addWidget(self._count_badge)
        root.addLayout(header)

        # Action row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self._add_files_btn = QPushButton("+ PDFs")
        self._add_files_btn.setObjectName("primaryButton")
        self._add_files_btn.clicked.connect(self.open_file_dialog)
        btn_row.addWidget(self._add_files_btn, 1)

        self._add_folder_btn = QPushButton("+ Folder")
        self._add_folder_btn.clicked.connect(self.open_folder_dialog)
        btn_row.addWidget(self._add_folder_btn, 1)

        self._clear_btn = QPushButton("Clear")
        self._clear_btn.clicked.connect(self.clear_requested.emit)
        btn_row.addWidget(self._clear_btn)
        root.addLayout(btn_row)

        # Drop hint banner
        self._drop_hint = QLabel("Drop PDF files or folders here")
        self._drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop_hint.setStyleSheet(
            "border: 1.5px dashed #334155; border-radius: 8px; "
            "padding: 12px; color: #94a3b8; background: #0c1425; font-size: 12px;"
        )
        root.addWidget(self._drop_hint)

        # Queue list
        self._list = QListWidget()
        self._list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self._list.currentItemChanged.connect(self._on_current_item_changed)
        root.addWidget(self._list, 1)

    # ── Public API ────────────────────────────────────────────────────────────

    def open_file_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Import PDF Files",
            "",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if files:
            self.files_dropped.emit([Path(f) for f in files])

    def open_folder_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Import Folder of PDFs")
        if folder:
            self.files_dropped.emit([Path(folder)])

    def add_job(self, job: ConversionJob) -> None:
        item = QListWidgetItem(self._list)
        item.setData(Qt.ItemDataRole.UserRole, job.job_id)
        card = _JobItemWidget(job, self._list)
        card.remove_clicked.connect(self.job_remove_requested.emit)
        item.setSizeHint(card.sizeHint())
        self._list.addItem(item)
        self._list.setItemWidget(item, card)
        self._items[job.job_id] = item
        self._widgets[job.job_id] = card
        self._update_count()

    def update_job(self, job: ConversionJob) -> None:
        card = self._widgets.get(job.job_id)
        item = self._items.get(job.job_id)
        if card is not None and item is not None:
            card.update_from_job(job)
            item.setSizeHint(card.sizeHint())

    def remove_job(self, job_id: str) -> None:
        item = self._items.pop(job_id, None)
        self._widgets.pop(job_id, None)
        if item is not None:
            row = self._list.row(item)
            if row >= 0:
                self._list.takeItem(row)
        self._update_count()

    def select_job(self, job_id: str | None) -> None:
        if job_id is None:
            self._list.clearSelection()
            return
        item = self._items.get(job_id)
        if item is not None:
            self._list.blockSignals(True)
            self._list.setCurrentItem(item)
            self._list.blockSignals(False)

    # ── Drag & Drop ───────────────────────────────────────────────────────────

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._drop_hint.setStyleSheet(
                "border: 1.5px dashed #3b82f6; border-radius: 8px; "
                "padding: 12px; color: #93c5fd; background: #172554; font-size: 12px;"
            )
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._drop_hint.setStyleSheet(
            "border: 1.5px dashed #334155; border-radius: 8px; "
            "padding: 12px; color: #94a3b8; background: #0c1425; font-size: 12px;"
        )
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_hint.setStyleSheet(
            "border: 1.5px dashed #334155; border-radius: 8px; "
            "padding: 12px; color: #94a3b8; background: #0c1425; font-size: 12px;"
        )
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()

    # ── Internal Slots ────────────────────────────────────────────────────────

    def _on_current_item_changed(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        job_id = current.data(Qt.ItemDataRole.UserRole)
        if job_id:
            self.job_selected.emit(str(job_id))

    def _update_count(self) -> None:
        n = len(self._items)
        self._count_badge.setText(f"{n} file" if n == 1 else f"{n} files")
