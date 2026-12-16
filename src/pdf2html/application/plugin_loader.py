"""Microkernel / Plugin Pattern loader for unlimited runtime extensibility."""

from __future__ import annotations

import importlib.util
import inspect
import logging
from pathlib import Path
import sys

from pdf2html.domain.events import PluginLoadedEvent
from pdf2html.domain.interfaces import (
    IConversionStrategy,
    IEventBus,
    IExporter,
    IHtmlToPdfStrategy,
    IPlugin,
    IPostProcessor,
)
from pdf2html.domain.models import PluginDescriptor
from .registry import EngineRegistry

logger = logging.getLogger(__name__)


class _TrackedPluginContext:
    """Scoped PluginContext that records everything a plugin registers."""

    def __init__(self, registry: EngineRegistry) -> None:
        self._registry = registry
        self.strategies: list[str] = []
        self.processors: list[str] = []
        self.exporters: list[str] = []
        self.html_to_pdf_strategies: list[str] = []

    def register_strategy(self, strategy: IConversionStrategy) -> None:
        self._registry.register_strategy(strategy)
        self.strategies.append(strategy.metadata.key)

    def register_processor(self, processor: IPostProcessor) -> None:
        self._registry.register_processor(processor)
        self.processors.append(processor.metadata.key)

    def register_exporter(self, exporter: IExporter) -> None:
        self._registry.register_exporter(exporter)
        self.exporters.append(exporter.key)

    def register_html_to_pdf_strategy(self, strategy: IHtmlToPdfStrategy) -> None:
        self._registry.register_html_to_pdf_strategy(strategy)
        self.html_to_pdf_strategies.append(strategy.metadata.key)


class PluginManager:
    """Discovers, isolates, loads, and hot-reloads Python plugins from disk."""

    def __init__(self, registry: EngineRegistry, event_bus: IEventBus) -> None:
        self._registry = registry
        self._event_bus = event_bus
        self._descriptors: dict[str, PluginDescriptor] = {}
        self._plugin_dirs: list[Path] = []

    @property
    def descriptors(self) -> list[PluginDescriptor]:
        return list(self._descriptors.values())

    @property
    def plugin_dirs(self) -> list[Path]:
        return list(self._plugin_dirs)

    def add_plugin_dir(self, directory: Path) -> None:
        resolved = directory.resolve()
        if resolved not in self._plugin_dirs:
            self._plugin_dirs.append(resolved)

    def load_all(self) -> list[PluginDescriptor]:
        loaded: list[PluginDescriptor] = []
        for directory in self._plugin_dirs:
            if not directory.exists() or not directory.is_dir():
                continue
            for py_file in sorted(directory.glob("*.py")):
                if py_file.name.startswith("_"):
                    continue
                loaded.extend(self.load_file(py_file))
        return loaded

    def load_file(self, file_path: Path) -> list[PluginDescriptor]:
        results: list[PluginDescriptor] = []
        module_name = f"pdf2html_user_plugin_{file_path.stem}_{abs(hash(str(file_path)))}"
        try:
            spec = importlib.util.spec_from_file_location(module_name, str(file_path))
            if spec is None or spec.loader is None:
                raise ImportError(f"Could not create module spec for {file_path}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)

            plugin_classes = [
                cls
                for _, cls in inspect.getmembers(module, inspect.isclass)
                if issubclass(cls, IPlugin)
                and cls is not IPlugin
                and cls.__module__ == module_name
            ]

            for plugin_cls in plugin_classes:
                instance: IPlugin = plugin_cls()
                tracked = _TrackedPluginContext(self._registry)
                instance.register(tracked)
                descriptor = PluginDescriptor(
                    plugin_id=instance.plugin_id,
                    name=instance.name,
                    version=instance.version,
                    author=instance.author,
                    description=instance.description,
                    source_path=str(file_path),
                    strategies=tuple(tracked.strategies),
                    processors=tuple(tracked.processors),
                    exporters=tuple(tracked.exporters),
                    html_to_pdf_strategies=tuple(tracked.html_to_pdf_strategies),
                )
                self._descriptors[descriptor.plugin_id] = descriptor
                self._event_bus.publish(PluginLoadedEvent(descriptor=descriptor))
                results.append(descriptor)
                logger.info(
                    "Loaded plugin '%s' v%s from %s",
                    descriptor.name,
                    descriptor.version,
                    file_path.name,
                )
        except Exception as exc:
            logger.exception("Failed loading plugin %s", file_path)
            err_descriptor = PluginDescriptor(
                plugin_id=f"error:{file_path.stem}",
                name=file_path.stem,
                version="0.0.0",
                author="Unknown",
                description="Failed to load plugin",
                source_path=str(file_path),
                error=str(exc),
            )
            self._descriptors[err_descriptor.plugin_id] = err_descriptor
            self._event_bus.publish(PluginLoadedEvent(descriptor=err_descriptor))
            results.append(err_descriptor)
        return results
