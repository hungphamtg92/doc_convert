"""Core domain models and value objects (framework-independent)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
import uuid


class JobStatus(str, Enum):
    """Lifecycle states of a conversion job."""

    PENDING = "pending"
    LOADING = "loading"
    CONVERTING = "converting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class HtmlSortMode(str, Enum):
    """Ordering strategies for centralizing HTML files into a single PDF."""

    NATURAL = "natural"
    NAME_ASC = "name_asc"
    NAME_DESC = "name_desc"
    MODIFIED_ASC = "modified_asc"
    MODIFIED_DESC = "modified_desc"
    MANUAL = "manual"


class PageSizePreset(str, Enum):
    """Standard paper sizes for HTML-to-PDF compilation."""

    A4 = "A4"
    LETTER = "Letter"
    LEGAL = "Legal"
    A3 = "A3"


class PageOrientation(str, Enum):
    """Page orientation for HTML-to-PDF compilation."""

    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"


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
    """Descriptor for a registered PDF-to-HTML conversion strategy."""

    key: str
    name: str
    description: str
    version: str = "1.0.0"
    author: str = "Built-in"


@dataclass(frozen=True, slots=True)
class HtmlToPdfStrategyMetadata:
    """Descriptor for a registered HTML-to-PDF compilation strategy."""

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
    html_to_pdf_strategies: tuple[str, ...] = ()
    error: str | None = None


@dataclass(slots=True)
class ConversionOptions:
    """Configuration controlling how a PDF is converted to HTML and exported."""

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
    page_range: tuple[int, int] | None = None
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
    """Telemetry metrics captured during PDF->HTML conversion."""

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
    """Output produced when a PDF->HTML conversion job finishes."""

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
    progress: float = 0.0
    status_message: str = "Queued"
    metadata: DocumentMetadata = field(default_factory=DocumentMetadata)
    result: ConversionResult | None = None
    error_message: str | None = None

    @property
    def filename(self) -> str:
        return self.source_path.name


# ── HTML Folder -> Single Ordered PDF Domain Models ───────────────────────────


@dataclass(slots=True)
class HtmlSourceItem:
    """Represents one imported HTML file in an ordered centralized PDF build."""

    source_path: Path
    relative_path: str = ""
    title: str = ""
    file_size_bytes: int = 0
    modified_ts: float = 0.0
    included: bool = True
    item_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def filename(self) -> str:
        return self.source_path.name

    @property
    def display_title(self) -> str:
        return self.title or self.source_path.stem


@dataclass(slots=True)
class HtmlToPdfOptions:
    """Configuration controlling how ordered HTML files are centralized into one PDF."""

    strategy_key: str = "chromium_print"
    sort_mode: HtmlSortMode = HtmlSortMode.NATURAL
    recursive_scan: bool = True
    document_title: str = "Compiled HTML Collection"
    document_author: str = "Pdf2Html Studio"
    page_size: PageSizePreset = PageSizePreset.A4
    orientation: PageOrientation = PageOrientation.PORTRAIT
    margin_mm: float = 14.0
    page_break_between_files: bool = True
    include_cover_page: bool = False
    add_bookmarks: bool = True
    add_page_numbers: bool = True
    save_centralized_html: bool = False
    output_pdf_path: Path | None = None

    def clone(self) -> HtmlToPdfOptions:
        return HtmlToPdfOptions(
            strategy_key=self.strategy_key,
            sort_mode=self.sort_mode,
            recursive_scan=self.recursive_scan,
            document_title=self.document_title,
            document_author=self.document_author,
            page_size=self.page_size,
            orientation=self.orientation,
            margin_mm=self.margin_mm,
            page_break_between_files=self.page_break_between_files,
            include_cover_page=self.include_cover_page,
            add_bookmarks=self.add_bookmarks,
            add_page_numbers=self.add_page_numbers,
            save_centralized_html=self.save_centralized_html,
            output_pdf_path=self.output_pdf_path,
        )


@dataclass(slots=True)
class HtmlToPdfResult:
    """Output produced when an ordered folder of HTML files is compiled into a PDF."""

    output_pdf_path: Path
    source_files_count: int
    total_pages: int
    pdf_size_bytes: int
    duration_ms: float
    strategy_used: str
    bookmarks: list[tuple[int, str, int]] = field(default_factory=list)
    centralized_html_path: Path | None = None
