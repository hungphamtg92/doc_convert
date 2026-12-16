"""Core domain models and value objects (framework-independent)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
import uuid


class JobStatus(str, Enum):
    """Lifecycle states of a PDF conversion job."""

    PENDING = "pending"
    LOADING = "loading"
    CONVERTING = "converting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class DocumentMetadata:
    """Extracted metadata from a source PDF document."""

    title: str = ""
    author: str = ""
    subject: str = ""
    page_count: int = 0
    file_size_bytes: int = 0
    is_encrypted: bool = False


@dataclass(frozen=True, slots=True)
class StrategyMetadata:
    """Descriptor for a registered conversion strategy."""

    key: str
    name: str
    description: str
    version: str = "1.0.0"
    author: str = "Built-in"


@dataclass(frozen=True, slots=True)
class ProcessorMetadata:
    """Descriptor for a registered HTML post-processor."""

    key: str
    name: str
    description: str
    default_order: int = 100
    default_enabled: bool = True
    version: str = "1.0.0"
    author: str = "Built-in"


@dataclass(frozen=True, slots=True)
class PluginDescriptor:
    """Metadata describing an installed/loaded plugin."""

    plugin_id: str
    name: str
    version: str
    author: str
    description: str
    source_path: str
    strategies: tuple[str, ...] = ()
    processors: tuple[str, ...] = ()
    exporters: tuple[str, ...] = ()
    error: str | None = None


@dataclass(slots=True)
class ConversionOptions:
    """Configuration controlling how a PDF is converted and exported."""

    strategy_key: str = "semantic_html"
    enabled_processors: list[str] = field(
        default_factory=lambda: [
            "toc_generator",
            "image_optimizer",
            "theme_injector",
        ]
    )
    exporter_key: str = "filesystem"
    theme: str = "modern_light"
    embed_images: bool = True
    extract_images: bool = True
    include_page_numbers: bool = True
    generate_toc: bool = True
    minify_html: bool = False
    image_dpi: int = 144
    page_range: tuple[int, int] | None = None  # 1-based inclusive (start, end)
    output_dir: Path | None = None
    extra_params: dict[str, Any] = field(default_factory=dict)

    def clone(self) -> ConversionOptions:
        """Return a deep copy safe for background worker execution."""
        return ConversionOptions(
            strategy_key=self.strategy_key,
            enabled_processors=list(self.enabled_processors),
            exporter_key=self.exporter_key,
            theme=self.theme,
            embed_images=self.embed_images,
            extract_images=self.extract_images,
            include_page_numbers=self.include_page_numbers,
            generate_toc=self.generate_toc,
            minify_html=self.minify_html,
            image_dpi=self.image_dpi,
            page_range=self.page_range,
            output_dir=self.output_dir,
            extra_params=dict(self.extra_params),
        )


@dataclass(slots=True)
class AssetItem:
    """Represents a binary asset (e.g. extracted image) produced during conversion."""

    filename: str
    mime_type: str
    data: bytes
    inline_placeholder: str = ""


@dataclass(slots=True)
class ConversionStats:
    """Telemetry metrics captured during conversion for the Inspector panel."""

    page_count: int = 0
    word_count: int = 0
    heading_count: int = 0
    image_count: int = 0
    html_size_bytes: int = 0
    duration_ms: float = 0.0
    strategy_used: str = ""
    processors_applied: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ConversionContext:
    """Mutable pipeline state passed across the Strategy and Post-Processors."""

    job_id: str
    source_path: Path
    options: ConversionOptions
    metadata: DocumentMetadata = field(default_factory=DocumentMetadata)
    title: str = ""
    body_html: str = ""
    head_styles: list[str] = field(default_factory=list)
    head_tags: list[str] = field(default_factory=list)
    sidebar_html: str = ""
    footer_html: str = ""
    scripts: list[str] = field(default_factory=list)
    assets: list[AssetItem] = field(default_factory=list)
    final_html: str = ""
    stats: ConversionStats = field(default_factory=ConversionStats)
    custom_data: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ConversionResult:
    """Immutable-intent output produced when a conversion job finishes."""

    job_id: str
    source_path: Path
    html_content: str
    assets: list[AssetItem] = field(default_factory=list)
    output_path: Path | None = None
    stats: ConversionStats = field(default_factory=ConversionStats)


@dataclass(slots=True)
class ConversionJob:
    """Aggregate root representing one PDF file queued in the GUI."""

    source_path: Path
    job_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: JobStatus = JobStatus.PENDING
    progress: float = 0.0  # 0.0 to 1.0
    status_message: str = "Queued"
    metadata: DocumentMetadata = field(default_factory=DocumentMetadata)
    result: ConversionResult | None = None
    error_message: str | None = None

    @property
    def filename(self) -> str:
        return self.source_path.name
