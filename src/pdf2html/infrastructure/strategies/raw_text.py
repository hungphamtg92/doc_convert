"""Raw Text Reader HTML Strategy — ultra-fast minimalist paragraph extraction."""

from __future__ import annotations

import html

from pdf2html.domain.interfaces import (
    CancellationToken,
    IConversionStrategy,
    IPdfReader,
    ProgressCallback,
)
from pdf2html.domain.models import ConversionContext, StrategyMetadata
from .semantic_html import _resolve_page_bounds


class RawTextHtmlStrategy(IConversionStrategy):
    """Ultra-fast minimalist HTML output optimized for speed and readability."""

    @property
    def metadata(self) -> StrategyMetadata:
        return StrategyMetadata(
            key="raw_text",
            name="Fast Minimalist Reader HTML",
            description=(
                "Ultra-fast plain paragraph extraction without images or complex "
                "positioning — ideal for very large PDFs."
            ),
            version="1.0.0",
            author="Pdf2Html Studio",
        )

    def convert(
        self,
        context: ConversionContext,
        reader: IPdfReader,
        on_progress: ProgressCallback | None = None,
        cancel_token: CancellationToken | None = None,
    ) -> ConversionContext:
        with reader.open_document(context.source_path) as doc:
            total = len(doc)
            start_idx, end_idx = _resolve_page_bounds(total, context.options.page_range)
            selected_count = max(end_idx - start_idx, 1)

            sections: list[str] = []
            for offset, page_idx in enumerate(range(start_idx, end_idx)):
                if cancel_token:
                    cancel_token.raise_if_cancelled()

                page = doc[page_idx]
                raw_text = page.get_text("text") or ""
                paragraphs = [
                    p.strip() for p in raw_text.split("\n\n") if p.strip()
                ]
                parts: list[str] = []
                if context.options.include_page_numbers:
                    parts.append(
                        f'  <div class="page-marker">Page {page_idx + 1}</div>'
                    )
                for para in paragraphs:
                    normalized = " ".join(para.splitlines())
                    parts.append(f"  <p>{html.escape(normalized)}</p>")

                sections.append(
                    f'<section class="pdf-page" id="page-{page_idx + 1}">\n'
                    + "\n".join(parts)
                    + "\n</section>"
                )

                if on_progress:
                    on_progress(
                        (offset + 1) / selected_count,
                        f"Fast extract: page {page_idx + 1}/{end_idx}",
                    )

            context.body_html = "\n\n".join(sections)
            context.stats.page_count = end_idx - start_idx
            return context
