"""Automatic Table of Contents sidebar generator post-processor."""

from __future__ import annotations

import html
import re

from pdf2html.domain.interfaces import CancellationToken, IPostProcessor
from pdf2html.domain.models import ConversionContext, ProcessorMetadata

_HEADING_TAG_RE = re.compile(
    r"<h([1-4])(?:\s+[^>]*)?>(.*?)</h\1>",
    re.IGNORECASE | re.DOTALL,
)
_STRIP_TAGS_RE = re.compile(r"<[^>]+>")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


class TocGeneratorProcessor(IPostProcessor):
    """Injects anchor IDs on headings and generates a navigable TOC sidebar."""

    @property
    def metadata(self) -> ProcessorMetadata:
        return ProcessorMetadata(
            key="toc_generator",
            name="Table of Contents Sidebar",
            description="Builds a sticky interactive navigation sidebar from detected headings.",
            default_order=10,
            default_enabled=True,
            version="1.0.0",
            author="Pdf2Html Studio",
        )

    def process(
        self,
        context: ConversionContext,
        cancel_token: CancellationToken | None = None,
    ) -> ConversionContext:
        if cancel_token:
            cancel_token.raise_if_cancelled()
        if not context.options.generate_toc:
            return context

        used_ids: set[str] = set()
        toc_entries: list[tuple[int, str, str]] = []

        def _replace_heading(match: re.Match[str]) -> str:
            level = int(match.group(1))
            inner_html = match.group(2)
            plain = html.unescape(_STRIP_TAGS_RE.sub("", inner_html)).strip()
            if not plain:
                return match.group(0)

            base_slug = _SLUG_RE.sub("-", plain.lower()).strip("-") or "section"
            slug = base_slug[:48]
            suffix = 2
            while slug in used_ids:
                slug = f"{base_slug[:42]}-{suffix}"
                suffix += 1
            used_ids.add(slug)

            toc_entries.append((level, slug, plain))
            return f'<h{level} id="{slug}">{inner_html}</h{level}>'

        updated_body = _HEADING_TAG_RE.sub(_replace_heading, context.body_html)
        context.body_html = updated_body

        if len(toc_entries) < 2:
            return context

        items_html = [
            '      <div class="toc-title">Contents</div>',
            '      <nav class="toc-nav">',
            '        <ul class="toc-list">',
        ]
        for level, slug, label in toc_entries:
            items_html.append(
                f'          <li class="toc-item toc-level-{level}">'
                f'<a href="#{slug}">{html.escape(label)}</a></li>'
            )
        items_html.extend(["        </ul>", "      </nav>"])
        context.sidebar_html = "\n".join(items_html)
        return context
