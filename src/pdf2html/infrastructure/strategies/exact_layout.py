"""Exact Fixed-Layout HTML Strategy preserving coordinates, fonts, and visual layout."""

from __future__ import annotations

from pdf2html.domain.interfaces import (
    CancellationToken,
    IConversionStrategy,
    IPdfReader,
    ProgressCallback,
)
from pdf2html.domain.models import ConversionContext, StrategyMetadata
from .semantic_html import _resolve_page_bounds

_EXACT_LAYOUT_CSS = """
.exact-pages-container {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 24px;
  padding: 16px 0;
}
.exact-page-sheet {
  position: relative;
  background: #ffffff;
  color: #111827;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.16);
  border-radius: 6px;
  overflow: hidden;
  border: 1px solid rgba(128, 128, 128, 0.2);
}
.exact-page-badge {
  font-size: 12px;
  font-weight: 600;
  opacity: 0.7;
  margin-bottom: -14px;
}
"""


class ExactLayoutHtmlStrategy(IConversionStrategy):
    """Preserves pixel-faithful PDF page dimensions, coordinates, and typography."""

    @property
    def metadata(self) -> StrategyMetadata:
        return StrategyMetadata(
            key="exact_layout",
            name="Exact Fixed-Layout HTML",
            description=(
                "Preserves exact page dimensions, coordinates, colors, and embedded "
                "visuals as centered page sheets."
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
        context.head_styles.append(_EXACT_LAYOUT_CSS)
        with reader.open_document(context.source_path) as doc:
            total = len(doc)
            start_idx, end_idx = _resolve_page_bounds(total, context.options.page_range)
            selected_count = max(end_idx - start_idx, 1)

            sheets: list[str] = ['<div class="exact-pages-container">']
            for offset, page_idx in enumerate(range(start_idx, end_idx)):
                if cancel_token:
                    cancel_token.raise_if_cancelled()

                page = doc[page_idx]
                rect = page.rect
                raw_page_html = page.get_text("html")

                if context.options.include_page_numbers:
                    sheets.append(
                        f'  <div class="exact-page-badge" id="page-{page_idx + 1}">'
                        f"Page {page_idx + 1}</div>"
                    )

                sheets.append(
                    f'  <section class="exact-page-sheet" '
                    f'style="width:{rect.width:.1f}pt;min-height:{rect.height:.1f}pt;">\n'
                    f"{raw_page_html}\n"
                    "  </section>"
                )

                if on_progress:
                    on_progress(
                        (offset + 1) / selected_count,
                        f"Exact layout: page {page_idx + 1}/{end_idx}",
                    )

            sheets.append("</div>")
            context.body_html = "\n".join(sheets)
            context.stats.page_count = end_idx - start_idx
            return context
