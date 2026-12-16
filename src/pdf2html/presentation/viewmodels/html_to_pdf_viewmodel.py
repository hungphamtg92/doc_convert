"""MVVM ViewModel for importing a folder of HTML files and compiling one ordered PDF."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from pdf2html.application.commands import (
    BuildOrderedPdfCommand,
    CancelHtmlToPdfCommand,
)
from pdf2html.application.html_centralizer import HtmlCentralizer
from pdf2html.application.html_ordering import HtmlFolderScanner, sort_html_items
from pdf2html.application.registry import EngineRegistry
from pdf2html.application.worker_manager import WorkerManager
from pdf2html.domain.events import (
    HtmlToPdfCancelledEvent,
    HtmlToPdfCompletedEvent,
    HtmlToPdfFailedEvent,
    HtmlToPdfProgressEvent,
    HtmlToPdfStartedEvent,
    PluginLoadedEvent,
)
from pdf2html.domain.interfaces import IEventBus
from pdf2html.domain.models import (
    HtmlSortMode,
    HtmlSourceItem,
    HtmlToPdfOptions,
    HtmlToPdfResult,
)


class HtmlToPdfViewModel(QObject):
    """Reactive ViewModel managing ordered HTML import, centralization, and PDF build."""

    items_changed = Signal(list)
    selected_item_changed = Signal(object)
    build_started = Signal(int, str)
    build_progress = Signal(float, str)
    build_completed = Signal(object)
    build_failed = Signal(str)
    build_cancelled = Signal()
    pdf_page_rendered = Signal(int, bytes, str)
    registry_updated = Signal()
    status_message = Signal(str)

    _ev_started = Signal(object)
    _ev_progress = Signal(object)
    _ev_completed = Signal(object)
    _ev_failed = Signal(object)
    _ev_cancelled = Signal(object)
    _ev_plugin = Signal(object)

    def __init__(
        self,
        registry: EngineRegistry,
        event_bus: IEventBus,
        worker_manager: WorkerManager,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._registry = registry
        self._event_bus = event_bus
        self._workers = worker_manager

        self._items: list[HtmlSourceItem] = []
        self._selected_item_id: str | None = None
        self._options = HtmlToPdfOptions()
        self._is_building = False
        self._last_result: HtmlToPdfResult | None = None

        self._ev_started.connect(self._on_started)
        self._ev_progress.connect(self._on_progress)
        self._ev_completed.connect(self._on_completed)
        self._ev_failed.connect(self._on_failed)
        self._ev_cancelled.connect(self._on_cancelled)
        self._ev_plugin.connect(lambda _e: self.registry_updated.emit())

        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(HtmlToPdfStartedEvent, self._ev_started.emit),
            self._event_bus.subscribe(HtmlToPdfProgressEvent, self._ev_progress.emit),
            self._event_bus.subscribe(HtmlToPdfCompletedEvent, self._ev_completed.emit),
            self._event_bus.subscribe(HtmlToPdfFailedEvent, self._ev_failed.emit),
            self._event_bus.subscribe(HtmlToPdfCancelledEvent, self._ev_cancelled.emit),
            self._event_bus.subscribe(PluginLoadedEvent, self._ev_plugin.emit),
        ]

    @property
    def registry(self) -> EngineRegistry:
        return self._registry

    @property
    def options(self) -> HtmlToPdfOptions:
        return self._options

    @property
    def items(self) -> list[HtmlSourceItem]:
        return list(self._items)

    @property
    def included_items(self) -> list[HtmlSourceItem]:
        return [it for it in self._items if it.included]

    @property
    def selected_item(self) -> HtmlSourceItem | None:
        if self._selected_item_id is None:
            return None
        for it in self._items:
            if it.item_id == self._selected_item_id:
                return it
        return None

    @property
    def is_building(self) -> bool:
        return self._is_building

    @property
    def last_result(self) -> HtmlToPdfResult | None:
        return self._last_result

    def import_paths(self, paths: list[Path]) -> list[HtmlSourceItem]:
        existing = {it.source_path.resolve() for it in self._items}
        discovered = HtmlFolderScanner.scan_paths(
            paths,
            recursive=self._options.recursive_scan,
            sort_mode=self._options.sort_mode,
            existing_paths=existing,
        )
        if not discovered:
            self.status_message.emit("No new HTML files found in selected path(s).")
            return []

        self._items.extend(discovered)
        if self._options.sort_mode != HtmlSortMode.MANUAL:
            self._items = sort_html_items(self._items, self._options.sort_mode)

        first_dir = next((p.resolve() for p in paths if p.is_dir()), None)
        if first_dir is not None:
            if self._options.document_title in ("", "Compiled HTML Collection"):
                self._options.document_title = first_dir.name
            if self._options.output_pdf_path is None:
                self._options.output_pdf_path = first_dir / f"{first_dir.name}_compiled.pdf"
        elif self._options.output_pdf_path is None:
            parent_dir = discovered[0].source_path.parent
            self._options.output_pdf_path = parent_dir / f"{parent_dir.name}_compiled.pdf"

        self.items_changed.emit(self.items)
        self.status_message.emit(
            f"Imported {len(discovered)} HTML file(s) ({len(self._items)} total in order)."
        )
        if self._selected_item_id is None and self._items:
            self.select_item(self._items[0].item_id)
        return discovered

    def select_item(self, item_id: str | None) -> None:
        self._selected_item_id = item_id
        self.selected_item_changed.emit(self.selected_item)

    def set_item_included(self, item_id: str, included: bool) -> None:
        for it in self._items:
            if it.item_id == item_id:
                it.included = included
                break

    def remove_item(self, item_id: str) -> None:
        self._items = [it for it in self._items if it.item_id != item_id]
        if self._selected_item_id == item_id:
            self._selected_item_id = self._items[0].item_id if self._items else None
            self.selected_item_changed.emit(self.selected_item)
        self.items_changed.emit(self.items)

    def clear_items(self) -> None:
        self._items.clear()
        self._selected_item_id = None
        self.items_changed.emit([])
        self.selected_item_changed.emit(None)
        self.status_message.emit("HTML queue cleared.")

    def set_sort_mode(self, mode: HtmlSortMode) -> None:
        self._options.sort_mode = mode
        if mode != HtmlSortMode.MANUAL:
            self._items = sort_html_items(self._items, mode)
            self.items_changed.emit(self.items)
            self.status_message.emit(f"Sorted HTML files by {mode.value}.")

    def move_item(self, item_id: str, delta: int) -> None:
        idx = next((i for i, it in enumerate(self._items) if it.item_id == item_id), -1)
        if idx < 0:
            return
        target = max(0, min(len(self._items) - 1, idx + delta))
        if target == idx:
            return
        item = self._items.pop(idx)
        self._items.insert(target, item)
        self._options.sort_mode = HtmlSortMode.MANUAL
        self.items_changed.emit(self.items)

    def move_item_to_edge(self, item_id: str, *, to_top: bool) -> None:
        idx = next((i for i, it in enumerate(self._items) if it.item_id == item_id), -1)
        if idx < 0:
            return
        item = self._items.pop(idx)
        if to_top:
            self._items.insert(0, item)
        else:
            self._items.append(item)
        self._options.sort_mode = HtmlSortMode.MANUAL
        self.items_changed.emit(self.items)

    def reorder_by_ids(self, ordered_ids: list[str]) -> None:
        by_id = {it.item_id: it for it in self._items}
        reordered = [by_id[iid] for iid in ordered_ids if iid in by_id]
        remaining = [it for it in self._items if it.item_id not in set(ordered_ids)]
        self._items = reordered + remaining
        self._options.sort_mode = HtmlSortMode.MANUAL
        self.items_changed.emit(self.items)

    def update_options(self, **kwargs) -> None:
        for key, value in kwargs.items():
            if hasattr(self._options, key):
                setattr(self._options, key, value)

    def build_centralized_preview_html(self) -> str:
        active = self.included_items
        if not active:
            return ""
        return HtmlCentralizer.build_centralized_html(
            active, self._options, for_preview=True
        )

    def build_pdf(self, output_pdf_path: Path | None = None) -> None:
        active = self.included_items
        if not active:
            self.build_failed.emit("Import and check at least one HTML file first.")
            return
        target = output_pdf_path or self._options.output_pdf_path
        if target is None:
            self.build_failed.emit("Choose an output PDF file path first.")
            return
        self._options.output_pdf_path = target
        cmd = BuildOrderedPdfCommand(
            worker_manager=self._workers,
            items=active,
            options=self._options,
            output_pdf_path=target,
        )
        cmd.execute()

    def cancel_build(self) -> None:
        CancelHtmlToPdfCommand(self._workers).execute()
        self.status_message.emit("Cancelling PDF compilation...")

    def request_output_pdf_page(self, page_index: int, zoom: float = 1.35) -> None:
        if self._last_result is None or not self._last_result.output_pdf_path.exists():
            return
        pdf_path = self._last_result.output_pdf_path

        def _done(png_bytes: bytes | None, err: str | None) -> None:
            self.pdf_page_rendered.emit(page_index, png_bytes or b"", err or "")

        self._workers.render_page_async(pdf_path, page_index, zoom, _done)

    def shutdown(self) -> None:
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()

    def _on_started(self, event: HtmlToPdfStartedEvent) -> None:
        self._is_building = True
        self.build_started.emit(event.file_count, str(event.output_path))
        self.status_message.emit(
            f"Compiling {event.file_count} ordered HTML file(s) to {event.output_path.name}..."
        )

    def _on_progress(self, event: HtmlToPdfProgressEvent) -> None:
        self.build_progress.emit(event.progress, event.message)

    def _on_completed(self, event: HtmlToPdfCompletedEvent) -> None:
        self._is_building = False
        self._last_result = event.result
        self.build_completed.emit(event.result)
        self.status_message.emit(
            f"Built {event.result.output_pdf_path.name} — "
            f"{event.result.total_pages} page(s) from {event.result.source_files_count} HTML file(s) "
            f"in {event.result.duration_ms:.0f} ms"
        )

    def _on_failed(self, event: HtmlToPdfFailedEvent) -> None:
        self._is_building = False
        self.build_failed.emit(event.error)
        self.status_message.emit(f"HTML→PDF failed: {event.error}")

    def _on_cancelled(self, _event: HtmlToPdfCancelledEvent) -> None:
        self._is_building = False
        self.build_cancelled.emit()
        self.status_message.emit("HTML→PDF compilation cancelled.")
