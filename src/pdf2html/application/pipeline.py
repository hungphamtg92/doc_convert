"""Chain of Responsibility / Pipes & Filters conversion pipeline."""

from __future__ import annotations

import re
import time

from pdf2html.domain.interfaces import (
    CancellationToken,
    IPdfReader,
    ProgressCallback,
)
from pdf2html.domain.models import (
    ConversionContext,
    ConversionOptions,
    ConversionResult,
)
from .html_builder import HtmlDocumentBuilder
from .registry import EngineRegistry

_TAG_RE = re.compile(r"<[^>]+>")
_HEADING_RE = re.compile(r"<h[1-6]\b", re.IGNORECASE)
_IMG_RE = re.compile(r"<img\b", re.IGNORECASE)


class ConversionPipeline:
    """Orchestrates Strategy -> Post-Processors -> HTML Builder -> Telemetry."""

    def __init__(self, registry: EngineRegistry, reader: IPdfReader) -> None:
        self._registry = registry
        self._reader = reader

    def execute(
        self,
        job_id: str,
        source_path,
        options: ConversionOptions,
        on_progress: ProgressCallback | None = None,
        cancel_token: CancellationToken | None = None,
    ) -> ConversionResult:
        started = time.perf_counter()
        if cancel_token:
            cancel_token.raise_if_cancelled()

        def report(fraction: float, message: str) -> None:
            if on_progress:
                on_progress(max(0.0, min(1.0, fraction)), message)

        report(0.02, "Reading PDF metadata...")
        metadata = self._reader.get_metadata(source_path)

        context = ConversionContext(
            job_id=job_id,
            source_path=source_path,
            options=options,
            metadata=metadata,
            title=metadata.title or source_path.stem,
        )

        # Stage 1: Execute chosen Strategy (0.05 -> 0.75)
        strategy = self._registry.strategies.get(options.strategy_key)
        report(0.05, f"Converting via {strategy.metadata.name}...")

        def strategy_progress(sub_fraction: float, msg: str) -> None:
            report(0.05 + (0.70 * max(0.0, min(1.0, sub_fraction))), msg)

        context = strategy.convert(
            context=context,
            reader=self._reader,
            on_progress=strategy_progress,
            cancel_token=cancel_token,
        )

        if cancel_token:
            cancel_token.raise_if_cancelled()

        # Stage 2: Execute enabled Post-Processors in user/default order (0.75 -> 0.92)
        active_keys = [
            k for k in options.enabled_processors if self._registry.processors.has(k)
        ]
        applied: list[str] = []
        total_procs = max(len(active_keys), 1)
        for idx, proc_key in enumerate(active_keys):
            if cancel_token:
                cancel_token.raise_if_cancelled()
            processor = self._registry.processors.get(proc_key)
            report(
                0.75 + (0.17 * (idx / total_procs)),
                f"Running {processor.metadata.name}...",
            )
            context = processor.process(context, cancel_token=cancel_token)
            applied.append(processor.metadata.name)

        # Stage 3: Build final HTML5 document unless a processor already finalized it
        report(0.94, "Assembling HTML5 document...")
        if not context.final_html:
            context.final_html = HtmlDocumentBuilder(context).build()

        # Run any late final-HTML processors (such as minifier) if enabled
        if options.minify_html and self._registry.processors.has("html_minifier"):
            if "html_minifier" not in active_keys:
                minifier = self._registry.processors.get("html_minifier")
                context = minifier.process(context, cancel_token=cancel_token)
                applied.append(minifier.metadata.name)

        # Stage 4: Compute telemetry stats
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        plain_text = _TAG_RE.sub(" ", context.body_html)
        words = len(plain_text.split())
        headings = len(_HEADING_RE.findall(context.body_html))
        images = max(len(context.assets), len(_IMG_RE.findall(context.body_html)))

        context.stats.page_count = context.stats.page_count or metadata.page_count
        context.stats.word_count = words
        context.stats.heading_count = headings
        context.stats.image_count = images
        context.stats.html_size_bytes = len(context.final_html.encode("utf-8"))
        context.stats.duration_ms = round(elapsed_ms, 2)
        context.stats.strategy_used = strategy.metadata.name
        context.stats.processors_applied = applied

        report(1.0, f"Completed in {elapsed_ms:.0f} ms")
        return ConversionResult(
            job_id=job_id,
            source_path=source_path,
            html_content=context.final_html,
            assets=context.assets,
            stats=context.stats,
        )
