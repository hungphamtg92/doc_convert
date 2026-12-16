"""Unit tests verifying Design Pattern compliance and extensibility contracts."""

from __future__ import annotations

from pathlib import Path

import pytest

from pdf2html.application.commands import ExportResultCommand
from pdf2html.application.event_bus import EventBus
from pdf2html.application.plugin_loader import PluginManager
from pdf2html.application.registry import ComponentRegistry, EngineRegistry
from pdf2html.bootstrap import create_container
from pdf2html.domain.events import DomainEvent, JobProgressEvent, PluginLoadedEvent
from pdf2html.domain.interfaces import (
    CancellationToken,
    ConversionCancelledError,
)
from pdf2html.domain.models import ConversionOptions


def test_event_bus_typed_wildcard_unsubscribe_and_isolation() -> None:
    bus = EventBus()
    received_specific: list[float] = []
    received_all: list[DomainEvent] = []

    def broken_handler(_ev: DomainEvent) -> None:
        raise RuntimeError("Simulated faulty subscriber")

    unsub = bus.subscribe(
        JobProgressEvent, lambda ev: received_specific.append(ev.progress)
    )
    bus.subscribe(DomainEvent, broken_handler)
    bus.subscribe(DomainEvent, lambda ev: received_all.append(ev))

    bus.publish(JobProgressEvent(job_id="j1", progress=0.5, message="halfway"))
    assert received_specific == [0.5]
    assert len(received_all) == 1

    unsub()
    bus.publish(JobProgressEvent(job_id="j1", progress=1.0, message="done"))
    assert received_specific == [0.5]
    assert len(received_all) == 2


def test_component_registry_lookup_and_overwrite_guard() -> None:
    reg: ComponentRegistry[str] = ComponentRegistry("Dummy")
    reg.register("alpha", "A")
    assert reg.has("alpha")
    assert reg.get("alpha") == "A"

    with pytest.raises(KeyError):
        reg.register("alpha", "B", overwrite=False)

    reg.register("alpha", "B", overwrite=True)
    assert reg.get("alpha") == "B"

    with pytest.raises(KeyError):
        reg.get("missing")


def test_plugin_manager_loads_real_custom_and_isolates_broken_plugins(
    tmp_path: Path, sample_pdf: Path
) -> None:
    root_plugins = Path(__file__).resolve().parent.parent / "plugins"
    container = create_container(plugin_dirs=[root_plugins])
    assert container.registry.processors.has("plugin_reading_time_footer")

    # Dynamically drop a brand new plugin into a temp plugin folder
    custom_plugin = tmp_path / "custom_banner_plugin.py"
    custom_plugin.write_text(
        """
from pdf2html.domain.interfaces import IPlugin, IPostProcessor, PluginContext
from pdf2html.domain.models import ConversionContext, ProcessorMetadata

class BannerProc(IPostProcessor):
    @property
    def metadata(self) -> ProcessorMetadata:
        return ProcessorMetadata(
            key="custom_banner",
            name="Custom Banner",
            description="Test dynamic plugin",
            default_order=50,
        )

    def process(self, context: ConversionContext, cancel_token=None) -> ConversionContext:
        context.body_html = "<div class='custom-banner'>EXTENDED</div>" + context.body_html
        return context

class BannerPlugin(IPlugin):
    plugin_id = "test.banner"
    name = "Banner Plugin"
    version = "1.0.0"

    def register(self, context: PluginContext) -> None:
        context.register_processor(BannerProc())
""",
        encoding="utf-8",
    )

    # Also drop a broken plugin to verify isolation
    broken_plugin = tmp_path / "broken_plugin.py"
    broken_plugin.write_text("raise SyntaxError('broken plugin')", encoding="utf-8")

    events: list[PluginLoadedEvent] = []
    container.event_bus.subscribe(PluginLoadedEvent, events.append)
    container.plugin_manager.add_plugin_dir(tmp_path)
    descriptors = container.plugin_manager.load_all()

    assert container.registry.processors.has("custom_banner")
    assert any(d.error is not None for d in descriptors)
    assert len(events) >= 2

    # Execute pipeline using the dynamically loaded plugin processor
    options = ConversionOptions(
        strategy_key="semantic_html",
        enabled_processors=["custom_banner", "theme_injector"],
    )
    result = container.pipeline.execute("j-ext", sample_pdf, options)
    assert "EXTENDED" in result.html_content
    container.worker_manager.shutdown(wait=True)


def test_cooperative_cancellation_aborts_pipeline(sample_pdf: Path) -> None:
    container = create_container()
    token = CancellationToken()
    token.cancel()

    with pytest.raises(ConversionCancelledError):
        container.pipeline.execute(
            "j-cancel",
            sample_pdf,
            ConversionOptions(strategy_key="semantic_html"),
            cancel_token=token,
        )
    container.worker_manager.shutdown(wait=True)


def test_export_command_writes_html_file(sample_pdf: Path, tmp_path: Path) -> None:
    container = create_container()
    result = container.pipeline.execute(
        "j-exp",
        sample_pdf,
        ConversionOptions(strategy_key="semantic_html", embed_images=True),
    )
    out_file = tmp_path / "exported.html"
    cmd = ExportResultCommand(container.registry, result, out_file)
    cmd.execute()

    assert cmd.exported_path == out_file.resolve()
    assert out_file.exists()
    content = out_file.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in content
    assert "Design Patterns Overview" in content
    container.worker_manager.shutdown(wait=True)
