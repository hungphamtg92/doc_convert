"""Generic thread-safe Registry + Factory pattern for pluggable components."""

from __future__ import annotations

import threading
from typing import Generic, TypeVar

from pdf2html.domain.interfaces import (
    IConversionStrategy,
    IExporter,
    IHtmlToPdfStrategy,
    IPostProcessor,
)

T = TypeVar("T")


class ComponentRegistry(Generic[T]):
    """Thread-safe keyed registry supporting runtime registration and lookup."""

    def __init__(self, category: str) -> None:
        self._category = category
        self._lock = threading.RLock()
        self._items: dict[str, T] = {}

    def register(self, key: str, item: T, *, overwrite: bool = True) -> None:
        if not key or not key.strip():
            raise ValueError(f"{self._category} key must be a non-empty string.")
        with self._lock:
            if not overwrite and key in self._items:
                raise KeyError(f"{self._category} '{key}' is already registered.")
            self._items[key] = item

    def unregister(self, key: str) -> bool:
        with self._lock:
            return self._items.pop(key, None) is not None

    def get(self, key: str) -> T:
        with self._lock:
            if key not in self._items:
                available = ", ".join(sorted(self._items.keys()))
                raise KeyError(
                    f"Unknown {self._category} '{key}'. Available: [{available}]"
                )
            return self._items[key]

    def has(self, key: str) -> bool:
        with self._lock:
            return key in self._items

    def keys(self) -> list[str]:
        with self._lock:
            return list(self._items.keys())

    def all(self) -> list[T]:
        with self._lock:
            return list(self._items.values())


class EngineRegistry:
    """Facade grouping Strategy, PostProcessor, Exporter, and HTML->PDF registries."""

    def __init__(self) -> None:
        self.strategies: ComponentRegistry[IConversionStrategy] = ComponentRegistry(
            "ConversionStrategy"
        )
        self.processors: ComponentRegistry[IPostProcessor] = ComponentRegistry(
            "PostProcessor"
        )
        self.exporters: ComponentRegistry[IExporter] = ComponentRegistry("Exporter")
        self.html_to_pdf_strategies: ComponentRegistry[IHtmlToPdfStrategy] = (
            ComponentRegistry("HtmlToPdfStrategy")
        )

    def register_strategy(self, strategy: IConversionStrategy) -> None:
        self.strategies.register(strategy.metadata.key, strategy)

    def register_processor(self, processor: IPostProcessor) -> None:
        self.processors.register(processor.metadata.key, processor)

    def register_exporter(self, exporter: IExporter) -> None:
        self.exporters.register(exporter.key, exporter)

    def register_html_to_pdf_strategy(self, strategy: IHtmlToPdfStrategy) -> None:
        self.html_to_pdf_strategies.register(strategy.metadata.key, strategy)

    def ordered_processors(self) -> list[IPostProcessor]:
        """Return all registered processors sorted by their default execution order."""
        return sorted(
            self.processors.all(),
            key=lambda p: (p.metadata.default_order, p.metadata.name.lower()),
        )
