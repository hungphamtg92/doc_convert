"""MVVM MainViewModel bridging thread-safe Domain EventBus to Qt Main-Thread Signals."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from pdf2html.application.commands import (
    CancelJobCommand,
    ConvertAllCommand,
    ConvertJobCommand,
    ExportResultCommand,
)
from pdf2html.application.plugin_loader import PluginManager
from pdf2html.application.registry import EngineRegistry
from pdf2html.application.worker_manager import WorkerManager
from pdf2html.domain.events import (
    JobAddedEvent,
    JobCancelledEvent,
    JobCompletedEvent,
    JobFailedEvent,
    JobMetadataLoadedEvent,
    JobProgressEvent,
    JobRemovedEvent,
    JobStartedEvent,
    PluginLoadedEvent,
)
from pdf2html.domain.interfaces import IEventBus
from pdf2html.domain.models import (
    ConversionJob,
    ConversionOptions,
    ConversionResult,
    JobStatus,
    PluginDescriptor,
)


class MainViewModel(QObject):
    """Reactive ViewModel holding application state with zero direct widget coupling."""

    # Signals emitted safely on the Qt main thread
    job_added = Signal(object)  # ConversionJob
    job_updated = Signal(object)  # ConversionJob
    job_removed = Signal(str)  # job_id
    selection_changed = Signal(object)  # ConversionJob | None
    preview_ready = Signal(str, object)  # job_id, ConversionResult
    pdf_page_rendered = Signal(str, int, bytes, str)  # job_id, page_idx, png_bytes, err
    registry_updated = Signal()
    status_message = Signal(str)
    export_succeeded = Signal(str)  # exported path str
    export_failed = Signal(str)  # error message

    # Internal thread-marshaling signals (worker thread -> Qt queued main-thread slot)
    _ev_metadata = Signal(object)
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
        plugin_manager: PluginManager,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._registry = registry
        self._event_bus = event_bus
        self._workers = worker_manager
        self._plugins = plugin_manager

        self._jobs: dict[str, ConversionJob] = {}
        self._job_order: list[str] = []
        self._selected_job_id: str | None = None
        self._auto_preview: bool = True

        # Initialize default options from registered processors
        default_procs = [
            p.metadata.key
            for p in self._registry.ordered_processors()
            if p.metadata.default_enabled
        ]
        self._options = ConversionOptions(
            strategy_key="semantic_html",
            enabled_processors=default_procs,
        )

        # Debounce timer for smooth live-preview refresh when tweaking options
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(160)
        self._refresh_timer.timeout.connect(self._reconvert_selected_for_preview)

        # Connect internal thread-safe marshaling signals
        self._ev_metadata.connect(self._on_metadata_loaded)
        self._ev_started.connect(self._on_job_started)
        self._ev_progress.connect(self._on_job_progress)
        self._ev_completed.connect(self._on_job_completed)
        self._ev_failed.connect(self._on_job_failed)
        self._ev_cancelled.connect(self._on_job_cancelled)
        self._ev_plugin.connect(self._on_plugin_loaded)

        # Subscribe to Domain EventBus
        self._unsubscribers: list[Callable[[], None]] = [
            self._event_bus.subscribe(JobMetadataLoadedEvent, self._ev_metadata.emit),
            self._event_bus.subscribe(JobStartedEvent, self._ev_started.emit),
            self._event_bus.subscribe(JobProgressEvent, self._ev_progress.emit),
            self._event_bus.subscribe(JobCompletedEvent, self._ev_completed.emit),
            self._event_bus.subscribe(JobFailedEvent, self._ev_failed.emit),
            self._event_bus.subscribe(JobCancelledEvent, self._ev_cancelled.emit),
            self._event_bus.subscribe(PluginLoadedEvent, self._ev_plugin.emit),
        ]

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def registry(self) -> EngineRegistry:
        return self._registry

    @property
    def plugin_manager(self) -> PluginManager:
        return self._plugins

    @property
    def worker_count(self) -> int:
        return self._workers.max_workers

    @property
    def options(self) -> ConversionOptions:
        return self._options

    @property
    def auto_preview(self) -> bool:
        return self._auto_preview

    @property
    def jobs(self) -> list[ConversionJob]:
        return [self._jobs[jid] for jid in self._job_order if jid in self._jobs]

    @property
    def selected_job(self) -> ConversionJob | None:
        if self._selected_job_id is None:
            return None
        return self._jobs.get(self._selected_job_id)

    # ── Job Management ────────────────────────────────────────────────────────

    def add_paths(self, paths: list[Path]) -> list[ConversionJob]:
        """Import PDF files or recursively scan dropped directories."""
        pdf_files: list[Path] = []
        existing_paths = {j.source_path.resolve() for j in self._jobs.values()}

        for raw in paths:
            p = raw.resolve()
            if p.is_dir():
                for child in sorted(p.rglob("*.pdf")):
                    if child.is_file() and child.resolve() not in existing_paths:
                        pdf_files.append(child)
                        existing_paths.add(child.resolve())
            elif p.is_file() and p.suffix.lower() == ".pdf":
                if p not in existing_paths:
                    pdf_files.append(p)
                    existing_paths.add(p)

        added: list[ConversionJob] = []
        for pdf in pdf_files:
            job = ConversionJob(
                source_path=pdf,
                status=JobStatus.LOADING,
                status_message="Reading PDF metadata...",
            )
            self._jobs[job.job_id] = job
            self._job_order.append(job.job_id)
            self._event_bus.publish(JobAddedEvent(job=job))
            self.job_added.emit(job)
            self._workers.load_metadata_async(job.job_id, pdf)
            added.append(job)

        if added:
            self.status_message.emit(f"Imported {len(added)} PDF file(s).")
            if self._selected_job_id is None:
                self.select_job(added[0].job_id)
        return added

    def select_job(self, job_id: str | None) -> None:
        if job_id == self._selected_job_id:
            return
        self._selected_job_id = job_id if (job_id in self._jobs) else None
        job = self.selected_job
        self.selection_changed.emit(job)
        if job is not None:
            if job.result is not None:
                self.preview_ready.emit(job.job_id, job.result)
            elif self._auto_preview and job.status in (
                JobStatus.PENDING,
                JobStatus.LOADING,
            ):
                self.convert_job(job.job_id, auto_export=False)

    def remove_job(self, job_id: str) -> None:
        if job_id not in self._jobs:
            return
        self._workers.cancel_job(job_id)
        self._jobs.pop(job_id, None)
        if job_id in self._job_order:
            self._job_order.remove(job_id)
        self._event_bus.publish(JobRemovedEvent(job_id=job_id))
        self.job_removed.emit(job_id)
        if self._selected_job_id == job_id:
            next_id = self._job_order[0] if self._job_order else None
            self.select_job(next_id)

    def clear_jobs(self) -> None:
        self._workers.cancel_all()
        ids = list(self._job_order)
        self._jobs.clear()
        self._job_order.clear()
        self._selected_job_id = None
        for jid in ids:
            self.job_removed.emit(jid)
        self.selection_changed.emit(None)
        self.status_message.emit("Queue cleared.")

    # ── Options & Pipeline Configuration ──────────────────────────────────────

    def set_auto_preview(self, enabled: bool) -> None:
        self._auto_preview = enabled

    def update_options(self, *, trigger_preview: bool = True, **kwargs) -> None:
        for key, value in kwargs.items():
            if hasattr(self._options, key):
                setattr(self._options, key, value)
        if trigger_preview and self._auto_preview and self._selected_job_id:
            self._refresh_timer.start()

    def set_enabled_processors(self, processor_keys: list[str]) -> None:
        self._options.enabled_processors = list(processor_keys)
        if self._auto_preview and self._selected_job_id:
            self._refresh_timer.start()

    def set_output_dir(self, output_dir: Path | None) -> None:
        self._options.output_dir = output_dir

    # ── Command Dispatch ──────────────────────────────────────────────────────

    def convert_job(self, job_id: str, *, auto_export: bool = False) -> None:
        job = self._jobs.get(job_id)
        if job is None:
            return
        cmd = ConvertJobCommand(
            self._workers, job, self._options, auto_export=auto_export
        )
        cmd.execute()

    def convert_selected(self, *, auto_export: bool = False) -> None:
        if self._selected_job_id:
            self.convert_job(self._selected_job_id, auto_export=auto_export)

    def convert_all(self, *, auto_export: bool = True) -> None:
        all_jobs = self.jobs
        if not all_jobs:
            self.status_message.emit("No PDF files in queue.")
            return
        cmd = ConvertAllCommand(
            self._workers, all_jobs, self._options, auto_export=auto_export
        )
        cmd.execute()
        self.status_message.emit(
            f"Converting {len(all_jobs)} PDF(s) across {self.worker_count} worker threads..."
        )

    def cancel_job(self, job_id: str) -> None:
        CancelJobCommand(self._workers, job_id).execute()

    def cancel_all(self) -> None:
        self._workers.cancel_all()
        self.status_message.emit("Cancelling active conversions...")

    def export_selected(self, output_path: Path) -> Path | None:
        job = self.selected_job
        if job is None or job.result is None:
            self.export_failed.emit("Select and convert a PDF before exporting.")
            return None
        try:
            cmd = ExportResultCommand(
                registry=self._registry,
                result=job.result,
                output_path=output_path,
                exporter_key=self._options.exporter_key,
            )
            cmd.execute()
            exported = cmd.exported_path
            self.job_updated.emit(job)
            if exported:
                self.export_succeeded.emit(str(exported))
                self.status_message.emit(f"Exported HTML to {exported}")
            return exported
        except Exception as exc:
            self.export_failed.emit(str(exc))
            return None

    def request_pdf_page_preview(
        self, job_id: str, page_index: int, zoom: float = 1.4
    ) -> None:
        job = self._jobs.get(job_id)
        if job is None:
            return

        def _done(png_bytes: bytes | None, err: str | None) -> None:
            self.pdf_page_rendered.emit(
                job_id, page_index, png_bytes or b"", err or ""
            )

        self._workers.render_page_async(job.source_path, page_index, zoom, _done)

    # ── Plugins ───────────────────────────────────────────────────────────────

    def reload_plugins(self) -> list[PluginDescriptor]:
        loaded = self._plugins.load_all()
        self.registry_updated.emit()
        self.status_message.emit(f"Reloaded plugins ({len(loaded)} discovered).")
        return loaded

    def load_plugin_file(self, file_path: Path) -> list[PluginDescriptor]:
        loaded = self._plugins.load_file(file_path)
        self.registry_updated.emit()
        return loaded

    def shutdown(self) -> None:
        self._refresh_timer.stop()
        for unsub in self._unsubscribers:
            unsub()
        self._unsubscribers.clear()
        self._workers.shutdown(wait=False)

    # ── Internal Event Handlers (Qt Main Thread) ──────────────────────────────

    def _reconvert_selected_for_preview(self) -> None:
        if self._selected_job_id and self._selected_job_id in self._jobs:
            self.convert_job(self._selected_job_id, auto_export=False)

    def _on_metadata_loaded(self, event: JobMetadataLoadedEvent) -> None:
        job = self._jobs.get(event.job_id)
        if job is None:
            return
        job.metadata = event.metadata
        if job.status == JobStatus.LOADING:
            job.status = JobStatus.PENDING
            job.status_message = f"{event.metadata.page_count} page(s) ready"
        self.job_updated.emit(job)
        if event.job_id == self._selected_job_id:
            self.selection_changed.emit(job)

    def _on_job_started(self, event: JobStartedEvent) -> None:
        job = self._jobs.get(event.job_id)
        if job is None:
            return
        job.status = JobStatus.CONVERTING
        job.progress = 0.02
        job.error_message = None
        job.status_message = "Starting..."
        self.job_updated.emit(job)

    def _on_job_progress(self, event: JobProgressEvent) -> None:
        job = self._jobs.get(event.job_id)
        if job is None:
            return
        job.progress = event.progress
        job.status_message = event.message
        self.job_updated.emit(job)

    def _on_job_completed(self, event: JobCompletedEvent) -> None:
        job = self._jobs.get(event.job_id)
        if job is None:
            return
        job.status = JobStatus.COMPLETED
        job.progress = 1.0
        job.result = event.result
        job.error_message = None
        ms = event.result.stats.duration_ms
        job.status_message = f"Done ({ms:.0f} ms)"
        self.job_updated.emit(job)
        if event.job_id == self._selected_job_id:
            self.preview_ready.emit(job.job_id, event.result)
        self.status_message.emit(
            f"Converted {job.filename} in {ms:.0f} ms "
            f"({event.result.stats.html_size_bytes / 1024:.1f} KB)"
        )

    def _on_job_failed(self, event: JobFailedEvent) -> None:
        job = self._jobs.get(event.job_id)
        if job is None:
            return
        job.status = JobStatus.FAILED
        job.error_message = event.error
        job.status_message = "Error"
        self.job_updated.emit(job)
        self.status_message.emit(f"Failed {job.filename}: {event.error}")

    def _on_job_cancelled(self, event: JobCancelledEvent) -> None:
        job = self._jobs.get(event.job_id)
        if job is None:
            return
        job.status = JobStatus.CANCELLED
        job.status_message = "Cancelled"
        self.job_updated.emit(job)

    def _on_plugin_loaded(self, event: PluginLoadedEvent) -> None:
        self.registry_updated.emit()
