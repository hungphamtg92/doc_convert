"""Example external plugin demonstrating unlimited extensibility.

Drop any .py file implementing `IPlugin` into the `plugins/` folder and click
'Plugins -> Hot-Reload All' (or restart the app) — no core code edits required!
"""

from __future__ import annotations

from datetime import datetime
import html
import re

from pdf2html.domain.interfaces import (
    CancellationToken,
    IPlugin,
    IPostProcessor,
    PluginContext,
)
from pdf2html.domain.models import ConversionContext, ProcessorMetadata

_TAG_STRIP_RE = re.compile(r"<[^>]+>")


class ReadingTimeFooterProcessor(IPostProcessor):
    """Adds an estimated reading-time badge and timestamped conversion footer."""

    @property
    def metadata(self) -> ProcessorMetadata:
        return ProcessorMetadata(
            key="plugin_reading_time_footer",
            name="Reading Time & Export Footer (Plugin)",
            description=(
                "Injects an estimated reading-time banner and clean conversion "
                "timestamp footer into the output HTML."
            ),
            default_order=45,
            default_enabled=True,
            version="1.0.0",
            author="Example Plugin",
        )

    def process(
        self,
        context: ConversionContext,
        cancel_token: CancellationToken | None = None,
    ) -> ConversionContext:
        if cancel_token:
            cancel_token.raise_if_cancelled()

        plain = _TAG_STRIP_RE.sub(" ", context.body_html)
        words = len(plain.split())
        minutes = max(1, round(words / 220))
        date_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        badge_css = """
.reading-meta-banner {
  display: inline-flex;
  gap: 12px;
  align-items: center;
  font-size: 12.5px;
  color: var(--muted, #64748b);
  background: var(--code-bg, #f1f5f9);
  border: 1px solid var(--border, #e2e8f0);
  border-radius: 999px;
  padding: 5px 14px;
  margin-bottom: 18px;
}
"""
        context.head_styles.append(badge_css)

        banner = (
            '<div class="reading-meta-banner">'
            f"<span>{words:,} words</span>"
            f"<span>•</span>"
            f"<span>~{minutes} min read</span>"
            f"<span>•</span>"
            f"<span>{context.metadata.page_count} page(s)</span>"
            "</div>\n"
        )
        context.body_html = banner + context.body_html

        source_name = html.escape(context.source_path.name)
        context.footer_html = (
            f"Generated from <strong>{source_name}</strong> via Pdf2Html Studio "
            f"on {date_str}"
        )
        return context


class ReadingTimeFooterPlugin(IPlugin):
    """Registers the ReadingTimeFooterProcessor into the application pipeline."""

    @property
    def plugin_id(self) -> str:
        return "example.reading_time_footer"

    @property
    def name(self) -> str:
        return "Reading Time & Footer Plugin"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def author(self) -> str:
        return "Pdf2Html Studio"

    @property
    def description(self) -> str:
        return "Sample plugin adding a reading-time badge and document footer."

    def register(self, context: PluginContext) -> None:
        context.register_processor(ReadingTimeFooterProcessor())
