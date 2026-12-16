"""Command Pattern implementations for PDF->HTML and HTML->PDF user actions."""

from __future__ import annotations

from pathlib import Path

from pdf2html.domain.interfaces import ICommand
from pdf2html.domain.models import (
    ConversionJob,
    ConversionOptions,
    ConversionResult,
    HtmlSourceItem,
    HtmlToPdfOptions,
)
from .registry import EngineRegistry
from .worker_manager import WorkerManager


class ConvertJobCommand(ICommand):
    """Starts background PDF->HTML conversion for a single ConversionJob."""

    def __init__(
        self,
        worker_manager: WorkerManager,
        job: ConversionJob,
        options: ConversionOptions,
        auto_export: bool = False,
    ) -> None:
        self._worker_manager = worker_manager
        self._job = job
        self._options = options
        self._auto_export = auto_export

    def execute(self) -> None:
        self._worker_manager.submit_conversion(
            job_id=self._job.job_id,
            source_path=self._job.source_path,
            options=self._options,
            auto_export=self._auto_export,
        )


class ConvertAllCommand(ICommand):
    """Starts parallel background PDF->HTML conversion for a batch of ConversionJobs."""

    def __init__(
        self,
        worker_manager: WorkerManager,
        jobs: list[ConversionJob],
        options: ConversionOptions,
        auto_export: bool = True,
    ) -> None:
        self._worker_manager = worker_manager
        self._jobs = jobs
        self._options = options
        self._auto_export = auto_export

    def execute(self) -> None:
        for job in self._jobs:
            self._worker_manager.submit_conversion(
                job_id=job.job_id,
                source_path=job.source_path,
                options=self._options,
                auto_export=self._auto_export,
            )


class CancelJobCommand(ICommand):
    """Cancels an active PDF->HTML conversion job cooperatively."""

    def __init__(self, worker_manager: WorkerManager, job_id: str) -> None:
        self._worker_manager = worker_manager
        self._job_id = job_id

    def execute(self) -> None:
        self._worker_manager.cancel_job(self._job_id)


class ExportResultCommand(ICommand):
    """Exports a completed ConversionResult via the configured IExporter."""

    def __init__(
        self,
        registry: EngineRegistry,
        result: ConversionResult,
        output_path: Path,
        exporter_key: str = "filesystem",
    ) -> None:
        self._registry = registry
        self._result = result
        self._output_path = output_path
        self._exporter_key = exporter_key
        self.exported_path: Path | None = None

    def execute(self) -> None:
        exporter = self._registry.exporters.get(self._exporter_key)
        self.exported_path = exporter.export(self._result, self._output_path)
        self._result.output_path = self.exported_path


class BuildOrderedPdfCommand(ICommand):
    """Starts compiling an ordered collection of HTML files into one PDF."""

    def __init__(
        self,
        worker_manager: WorkerManager,
        items: list[HtmlSourceItem],
        options: HtmlToPdfOptions,
        output_pdf_path: Path,
    ) -> None:
        self._worker_manager = worker_manager
        self._items = items
        self._options = options
        self._output_pdf_path = output_pdf_path

    def execute(self) -> None:
        self._worker_manager.submit_html_to_pdf(
            items=self._items,
            options=self._options,
            output_pdf_path=self._output_pdf_path,
        )


class CancelHtmlToPdfCommand(ICommand):
    """Cancels an active HTML-to-PDF compilation job cooperatively."""

    def __init__(self, worker_manager: WorkerManager) -> None:
        self._worker_manager = worker_manager

    def execute(self) -> None:
        self._worker_manager.cancel_html_to_pdf()
