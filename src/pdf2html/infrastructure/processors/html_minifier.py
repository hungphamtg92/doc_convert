"""Lightweight safe HTML minifier post-processor."""

from __future__ import annotations

import re

from pdf2html.domain.interfaces import CancellationToken, IPostProcessor
from pdf2html.domain.models import ConversionContext, ProcessorMetadata

_INTER_TAG_WS_RE = re.compile(r">\s+<")
_HTML_COMMENT_RE = re.compile(r"<!--(?!\[if).*?-->", re.DOTALL)


class HtmlMinifierProcessor(IPostProcessor):
    """Reduces HTML file size by stripping comments and redundant inter-tag whitespace."""

    @property
    def metadata(self) -> ProcessorMetadata:
        return ProcessorMetadata(
            key="html_minifier",
            name="HTML Compact Minifier",
            description="Removes HTML comments and collapses inter-tag whitespace for smaller output files.",
            default_order=90,
            default_enabled=False,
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

        if context.final_html:
            compact = _HTML_COMMENT_RE.sub("", context.final_html)
            compact = _INTER_TAG_WS_RE.sub("><", compact)
            context.final_html = compact.strip()
        elif context.body_html:
            compact = _HTML_COMMENT_RE.sub("", context.body_html)
            compact = _INTER_TAG_WS_RE.sub("><", compact)
            context.body_html = compact.strip()
        return context
