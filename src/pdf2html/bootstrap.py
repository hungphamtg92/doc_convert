"""Composition Root / Dependency Injection container wiring all layers cleanly."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pdf2html.application.event_bus import EventBus
from pdf2html.application.pipeline import ConversionPipeline
from pdf2html.application.plugin_loader import PluginManager
from pdf2html.application.registry import EngineRegistry
from pdf2html.application.worker_manager import WorkerManager
from pdf2html.infrastructure.exporters import FilesystemExporter
from pdf2html.infrastructure.html_to_pdf import (
    ChromiumHtmlToPdfStrategy,
    PyMuPdfStoryHtmlToPdfStrategy,
)
from pdf2html.infrastructure.pdf_reader import PyMuPdfReader
from pdf2html.infrastructure.processors import (
    HtmlMinifierProcessor,
    ImageOptimizerProcessor,
    ThemeInjectorProcessor,
    TocGeneratorProcessor,
)
from pdf2html.infrastructure.strategies import (
    ExactLayoutHtmlStrategy,
    RawTextHtmlStrategy,
    SemanticHtmlStrategy,
)


@dataclass(slots=True)
class AppContainer:
    """Dependency Injection container holding wired application singletons."""

    event_bus: EventBus
    registry: EngineRegistry
    reader: PyMuPdfReader
    pipeline: ConversionPipeline
    worker_manager: WorkerManager
    plugin_manager: PluginManager


def create_container(
    plugin_dirs: list[Path] | None = None,
    max_workers: int | None = None,
) -> AppContainer:
    """Construct and wire the full Clean Architecture dependency graph."""
    event_bus = EventBus()
    registry = EngineRegistry()
    reader = PyMuPdfReader(max_cached_pages=48)

    registry.register_strategy(SemanticHtmlStrategy())
    registry.register_strategy(ExactLayoutHtmlStrategy())
    registry.register_strategy(RawTextHtmlStrategy())

    registry.register_html_to_pdf_strategy(ChromiumHtmlToPdfStrategy())
    registry.register_html_to_pdf_strategy(PyMuPdfStoryHtmlToPdfStrategy())

    registry.register_processor(TocGeneratorProcessor())
    registry.register_processor(ImageOptimizerProcessor())
    registry.register_processor(ThemeInjectorProcessor())
    registry.register_processor(HtmlMinifierProcessor())

    registry.register_exporter(FilesystemExporter())

    pipeline = ConversionPipeline(registry=registry, reader=reader)
    worker_manager = WorkerManager(
        pipeline=pipeline,
        registry=registry,
        reader=reader,
        event_bus=event_bus,
        max_workers=max_workers,
    )

    plugin_manager = PluginManager(registry=registry, event_bus=event_bus)
    if plugin_dirs:
        for directory in plugin_dirs:
            plugin_manager.add_plugin_dir(directory)
        plugin_manager.load_all()

    return AppContainer(
        event_bus=event_bus,
        registry=registry,
        reader=reader,
        pipeline=pipeline,
        worker_manager=worker_manager,
        plugin_manager=plugin_manager,
    )
