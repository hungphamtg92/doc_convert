"""Typed domain events for the Observer / EventBus pattern."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .models import (
    ConversionJob,
    ConversionResult,
    DocumentMetadata,
    HtmlToPdfResult,
    PluginDescriptor,
)


@dataclass(frozen=True, slots=True)
class DomainEvent:
    """Base class for all domain events."""

    timestamp: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc),
        kw_only=True,
    )


@dataclass(frozen=True, slots=True)
class JobAddedEvent(DomainEvent):
    job: ConversionJob


@dataclass(frozen=True, slots=True)
class JobRemovedEvent(DomainEvent):
    job_id: str


@dataclass(frozen=True, slots=True)
class JobMetadataLoadedEvent(DomainEvent):
    job_id: str
    metadata: DocumentMetadata


@dataclass(frozen=True, slots=True)
class JobStartedEvent(DomainEvent):
    job_id: str
    strategy_key: str


@dataclass(frozen=True, slots=True)
class JobProgressEvent(DomainEvent):
    job_id: str
    progress: float
    message: str = ""


@dataclass(frozen=True, slots=True)
class JobCompletedEvent(DomainEvent):
    job_id: str
    result: ConversionResult


@dataclass(frozen=True, slots=True)
class JobFailedEvent(DomainEvent):
    job_id: str
    error: str


@dataclass(frozen=True, slots=True)
class JobCancelledEvent(DomainEvent):
    job_id: str


@dataclass(frozen=True, slots=True)
class PluginLoadedEvent(DomainEvent):
    descriptor: PluginDescriptor


# ── HTML Folder -> Ordered PDF Domain Events ──────────────────────────────────


@dataclass(frozen=True, slots=True)
class HtmlToPdfStartedEvent(DomainEvent):
    file_count: int
    output_path: Path
    strategy_key: str


@dataclass(frozen=True, slots=True)
class HtmlToPdfProgressEvent(DomainEvent):
    progress: float
    current_index: int
    total_files: int
    message: str = ""


@dataclass(frozen=True, slots=True)
class HtmlToPdfCompletedEvent(DomainEvent):
    result: HtmlToPdfResult


@dataclass(frozen=True, slots=True)
class HtmlToPdfFailedEvent(DomainEvent):
    error: str


@dataclass(frozen=True, slots=True)
class HtmlToPdfCancelledEvent(DomainEvent):
    pass
