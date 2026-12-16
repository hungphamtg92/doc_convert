"""Abstract interfaces and contracts enforcing Dependency Inversion (SOLID)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, TypeVar

from .events import DomainEvent
from .models import (
    ConversionContext,
    ConversionResult,
    DocumentMetadata,
    HtmlSourceItem,
    HtmlToPdfOptions,
    HtmlToPdfResult,
    HtmlToPdfStrategyMetadata,
    ProcessorMetadata,
    StrategyMetadata,
)

EventT = TypeVar("EventT", bound=DomainEvent)
ProgressCallback = Callable[[float, str], None]


class CancellationToken:
    """Cooperative cancellation token checked across long-running stages."""

    def __init__(self) -> None:
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    def raise_if_cancelled(self) -> None:
        if self._cancelled:
            raise ConversionCancelledError("Operation was cancelled by user.")


class ConversionCancelledError(Exception):
    """Raised when a job is cooperatively cancelled mid-conversion."""


class IConversionStrategy(ABC):
    """Strategy Pattern: defines a pluggable PDF-to-HTML conversion algorithm."""

    @property
    @abstractmethod
    def metadata(self) -> StrategyMetadata:
        """Return descriptive metadata identifying this strategy."""

    @abstractmethod
    def convert(
        self,
        context: ConversionContext,
        reader: IPdfReader,
        on_progress: ProgressCallback | None = None,
        cancel_token: CancellationToken | None = None,
    ) -> ConversionContext:
        """Transform PDF content via reader into populated HTML fragments in context."""


class IHtmlToPdfStrategy(ABC):
    """Strategy Pattern: defines a pluggable HTML-collection-to-single-PDF engine."""

    @property
    @abstractmethod
    def metadata(self) -> HtmlToPdfStrategyMetadata:
        """Return descriptive metadata identifying this HTML->PDF engine."""

    @abstractmethod
    def compile_to_pdf(
        self,
        items: list[HtmlSourceItem],
        options: HtmlToPdfOptions,
        output_pdf_path: Path,
        on_progress: ProgressCallback | None = None,
        cancel_token: CancellationToken | None = None,
    ) -> HtmlToPdfResult:
        """Centralize ordered HTML items and compile them into one output PDF."""


class IPostProcessor(ABC):
    """Chain of Responsibility / Pipes & Filters: transforms ConversionContext."""

    @property
    @abstractmethod
    def metadata(self) -> ProcessorMetadata:
        """Return descriptive metadata and default ordering for this processor."""

    @abstractmethod
    def process(
        self,
        context: ConversionContext,
        cancel_token: CancellationToken | None = None,
    ) -> ConversionContext:
        """Mutate or enrich the conversion context and return it."""


class IExporter(ABC):
    """Exporter / Output Strategy: persists ConversionResult to a destination."""

    @property
    @abstractmethod
    def key(self) -> str:
        """Unique registry key for this exporter."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-friendly display name."""

    @abstractmethod
    def export(self, result: ConversionResult, output_path: Path) -> Path:
        """Write HTML and optional assets to output_path and return primary path."""


class IPdfReader(ABC):
    """Adapter / Facade interface abstracting the underlying PDF engine."""

    @abstractmethod
    def get_metadata(self, pdf_path: Path) -> DocumentMetadata:
        """Extract document-level metadata quickly without converting all pages."""

    @abstractmethod
    def render_page_png(
        self, pdf_path: Path, page_index: int, zoom: float = 1.5
    ) -> bytes:
        """Render a single 0-based PDF page into PNG bytes for visual preview."""

    @abstractmethod
    def open_document(self, pdf_path: Path):
        """Return a context-managed handle for full conversion access."""


class IEventBus(ABC):
    """Observer / Pub-Sub bus decoupling producers from consumers."""

    @abstractmethod
    def subscribe(
        self, event_type: type[EventT], handler: Callable[[EventT], None]
    ) -> Callable[[], None]:
        """Register a subscriber and return an unsubscribe callable."""

    @abstractmethod
    def publish(self, event: DomainEvent) -> None:
        """Broadcast an event to all subscribers matching its type."""


class ICommand(ABC):
    """Command Pattern: encapsulates an executable application action."""

    @abstractmethod
    def execute(self) -> None:
        """Execute the command."""


class PluginContext(Protocol):
    """Capability surface passed to external plugins during registration."""

    def register_strategy(self, strategy: IConversionStrategy) -> None: ...

    def register_processor(self, processor: IPostProcessor) -> None: ...

    def register_exporter(self, exporter: IExporter) -> None: ...

    def register_html_to_pdf_strategy(self, strategy: IHtmlToPdfStrategy) -> None: ...


class IPlugin(ABC):
    """Microkernel / Plugin Pattern contract for unlimited extensibility."""

    @property
    @abstractmethod
    def plugin_id(self) -> str: ...

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def version(self) -> str: ...

    @property
    def author(self) -> str:
        return "Community"

    @property
    def description(self) -> str:
        return ""

    @abstractmethod
    def register(self, context: PluginContext) -> None:
        """Register any combination of strategies, processors, or exporters."""
