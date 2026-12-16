"""High-performance multi-threaded WorkerManager keeping the GUI 60fps smooth."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
import os
from pathlib import Path
import threading
import time

from pdf2html.domain.events import (
    JobCancelledEvent,
    JobCompletedEvent,
    JobFailedEvent,
    JobMetadataLoadedEvent,
    JobProgressEvent,
    JobStartedEvent,
)
from pdf2html.domain.interfaces import (
    CancellationToken,
    ConversionCancelledError,
    IEventBus,
    IPdfReader,
)
from pdf2html.domain.models import ConversionOptions, ConversionResult
from .pipeline import ConversionPipeline
from .registry import EngineRegistry


class WorkerManager:
    """Runs PDF metadata parsing, conversions, and page previews off the UI thread."""

    def __init__(
        self,
        pipeline: ConversionPipeline,
        registry: EngineRegistry,
        reader: IPdfReader,
        event_bus: IEventBus,
        max_workers: int | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._registry = registry
        self._reader = reader
        self._event_bus = event_bus
        cpu_count = os.cpu_count() or 4
        self._max_workers = max_workers or max(2, min(8, cpu_count))
        self._executor = ThreadPoolExecutor(
            max_workers=self._max_workers,
            thread_name_prefix="pdf2html-worker",
        )
        self._preview_executor = ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="pdf2html-preview",
        )
        self._lock = threading.RLock()
        self._tokens: dict[str, CancellationToken] = {}
        self._futures: dict[str, Future[ConversionResult | None]] = {}

    @property
    def max_workers(self) -> int:
        return self._max_workers

    def load_metadata_async(self, job_id: str, pdf_path: Path) -> Future[None]:
        """Extract PDF metadata in the background and publish JobMetadataLoadedEvent."""

        def _task() -> None:
            try:
                metadata = self._reader.get_metadata(pdf_path)
                self._event_bus.publish(
                    JobMetadataLoadedEvent(job_id=job_id, metadata=metadata)
                )
            except Exception as exc:
                self._event_bus.publish(
                    JobFailedEvent(job_id=job_id, error=f"Failed reading PDF: {exc}")
                )

        return self._preview_executor.submit(_task)

    def render_page_async(
        self,
        pdf_path: Path,
        page_index: int,
        zoom: float,
        callback: Callable[[bytes | None, str | None], None],
    ) -> Future[None]:
        """Render a single PDF page to PNG bytes off the UI thread."""

        def _task() -> None:
            try:
                png_bytes = self._reader.render_page_png(
                    pdf_path, page_index=page_index, zoom=zoom
                )
                callback(png_bytes, None)
            except Exception as exc:
                callback(None, str(exc))

        return self._preview_executor.submit(_task)

    def submit_conversion(
        self,
        job_id: str,
        source_path: Path,
        options: ConversionOptions,
        auto_export: bool = False,
    ) -> Future[ConversionResult | None]:
        """Queue a PDF conversion job with throttled progress and cooperative cancellation."""
        options_snapshot = options.clone()
        token = CancellationToken()
        with self._lock:
            existing = self._tokens.get(job_id)
            if existing:
                existing.cancel()
            self._tokens[job_id] = token

        def _task() -> ConversionResult | None:
            last_emit = 0.0

            def is_active_token() -> bool:
                with self._lock:
                    return self._tokens.get(job_id) is token

            def throttled_progress(fraction: float, msg: str) -> None:
                nonlocal last_emit
                if not is_active_token():
                    return
                now = time.monotonic()
                if fraction >= 1.0 or (now - last_emit) >= 0.035:
                    last_emit = now
                    self._event_bus.publish(
                        JobProgressEvent(job_id=job_id, progress=fraction, message=msg)
                    )

            if is_active_token():
                self._event_bus.publish(
                    JobStartedEvent(job_id=job_id, strategy_key=options_snapshot.strategy_key)
                )
            try:
                result = self._pipeline.execute(
                    job_id=job_id,
                    source_path=source_path,
                    options=options_snapshot,
                    on_progress=throttled_progress,
                    cancel_token=token,
                )
                if auto_export and options_snapshot.output_dir is not None:
                    exporter = self._registry.exporters.get(options_snapshot.exporter_key)
                    out_file = options_snapshot.output_dir / f"{source_path.stem}.html"
                    result.output_path = exporter.export(result, out_file)

                if is_active_token():
                    self._event_bus.publish(
                        JobCompletedEvent(job_id=job_id, result=result)
                    )
                return result
            except ConversionCancelledError:
                if is_active_token():
                    self._event_bus.publish(JobCancelledEvent(job_id=job_id))
                return None
            except Exception as exc:
                if is_active_token():
                    self._event_bus.publish(JobFailedEvent(job_id=job_id, error=str(exc)))
                return None
            finally:
                with self._lock:
                    if self._tokens.get(job_id) is token:
                        self._tokens.pop(job_id, None)
                        self._futures.pop(job_id, None)

        future = self._executor.submit(_task)
        with self._lock:
            self._futures[job_id] = future
        return future

    def cancel_job(self, job_id: str) -> bool:
        with self._lock:
            token = self._tokens.get(job_id)
            if token is not None:
                token.cancel()
                return True
        return False

    def cancel_all(self) -> None:
        with self._lock:
            for token in self._tokens.values():
                token.cancel()

    def shutdown(self, wait: bool = False) -> None:
        self.cancel_all()
        self._executor.shutdown(wait=wait, cancel_futures=True)
        self._preview_executor.shutdown(wait=wait, cancel_futures=True)
