"""Semantic Reflowable HTML5 Strategy — headings, paragraphs, lists, tables & images."""

from __future__ import annotations

from collections import Counter
import html
import re

from pdf2html.domain.interfaces import (
    CancellationToken,
    IConversionStrategy,
    IPdfReader,
    ProgressCallback,
)
from pdf2html.domain.models import (
    AssetItem,
    ConversionContext,
    StrategyMetadata,
)

_BULLET_RE = re.compile(r"^[\u2022\u2023\u25e6\u2043\u2219\-\*]\s+(.*)$")
_ORDERED_RE = re.compile(r"^\d+[\.\)]\s+(.*)$")
_MONO_HINTS = ("mono", "courier", "consolas", "code", "menlo", "fira")


def _resolve_page_bounds(
    total_pages: int, page_range: tuple[int, int] | None
) -> tuple[int, int]:
    if total_pages == 0:
        return (0, 0)
    if page_range is None:
        return (0, total_pages)
    start = max(1, page_range[0]) - 1
    end = min(total_pages, page_range[1])
    if start >= end:
        return (0, total_pages)
    return (start, end)


class SemanticHtmlStrategy(IConversionStrategy):
    """Extracts clean, responsive semantic HTML5 with inferred heading hierarchy."""

    @property
    def metadata(self) -> StrategyMetadata:
        return StrategyMetadata(
            key="semantic_html",
            name="Semantic Reflowable HTML5",
            description=(
                "Clean responsive HTML5 with inferred headings, paragraphs, "
                "lists, tables, hyperlinks, and extracted images."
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

            # Fast first pass: estimate dominant body font size across sampled pages
            body_font_size = self._estimate_body_font_size(doc, start_idx, end_idx)

            page_sections: list[str] = []
            image_counter = 0

            for offset, page_idx in enumerate(range(start_idx, end_idx)):
                if cancel_token:
                    cancel_token.raise_if_cancelled()

                page = doc[page_idx]
                page_html_parts: list[str] = []

                if context.options.include_page_numbers:
                    page_html_parts.append(
                        f'  <div class="page-marker" data-page="{page_idx + 1}">'
                        f"Page {page_idx + 1}</div>"
                    )

                # Extract structured blocks sorted top-to-bottom, left-to-right
                raw_dict = page.get_text("dict")
                blocks = sorted(
                    raw_dict.get("blocks", []),
                    key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)),
                )

                # Detect tables efficiently only when vector grid lines exist
                table_bboxes: list[tuple[float, float, float, float]] = []
                table_html_map: list[tuple[float, str]] = []
                if hasattr(page, "find_tables"):
                    try:
                        drawings = page.get_drawings()
                        if len(drawings) >= 4:
                            tables = page.find_tables(strategy="lines")
                            for tbl in tables.tables:
                                extracted = tbl.extract()
                                if extracted and len(extracted) >= 2:
                                    table_bboxes.append(tbl.bbox)
                                    table_html_map.append(
                                        (tbl.bbox[1], self._render_table_html(extracted))
                                    )
                    except Exception:
                        pass

                rendered_tables: set[int] = set()
                open_list_tag: str | None = None

                def close_list() -> None:
                    nonlocal open_list_tag
                    if open_list_tag:
                        page_html_parts.append(f"  </{open_list_tag}>")
                        open_list_tag = None

                for block in blocks:
                    b_top = block["bbox"][1]
                    # Flush any tables positioned before this block
                    for t_idx, (t_top, t_html) in enumerate(table_html_map):
                        if t_idx not in rendered_tables and t_top <= b_top:
                            close_list()
                            page_html_parts.append(t_html)
                            rendered_tables.add(t_idx)

                    # Skip text blocks already captured inside a detected table
                    if block.get("type") == 0 and self._inside_any_bbox(
                        block["bbox"], table_bboxes
                    ):
                        continue

                    b_type = block.get("type")
                    if b_type == 1 and context.options.extract_images:
                        close_list()
                        img_bytes = block.get("image")
                        ext = (block.get("ext") or "png").lower()
                        if img_bytes:
                            image_counter += 1
                            filename = f"page_{page_idx + 1}_img_{image_counter}.{ext}"
                            mime = self._mime_from_ext(ext)
                            placeholder = f"__ASSET_URL_{filename}__"
                            context.assets.append(
                                AssetItem(
                                    filename=filename,
                                    mime_type=mime,
                                    data=img_bytes,
                                    inline_placeholder=placeholder,
                                )
                            )
                            page_html_parts.append(
                                '  <figure class="doc-figure">\n'
                                f'    <img src="{placeholder}" alt="Figure {image_counter} (Page {page_idx + 1})">\n'
                                "  </figure>"
                            )
                    elif b_type == 0:
                        rendered, list_kind = self._render_text_block(
                            block, body_font_size
                        )
                        if not rendered:
                            continue
                        if list_kind is not None:
                            if open_list_tag != list_kind:
                                close_list()
                                open_list_tag = list_kind
                                page_html_parts.append(f"  <{list_kind}>")
                            page_html_parts.append(f"    {rendered}")
                        else:
                            close_list()
                            page_html_parts.append(f"  {rendered}")

                # Flush any remaining tables on this page
                for t_idx, (_, t_html) in enumerate(table_html_map):
                    if t_idx not in rendered_tables:
                        close_list()
                        page_html_parts.append(t_html)

                close_list()
                section_body = "\n".join(page_html_parts)
                page_sections.append(
                    f'<section class="pdf-page" id="page-{page_idx + 1}">\n'
                    f"{section_body}\n"
                    "</section>"
                )

                if on_progress:
                    on_progress(
                        (offset + 1) / selected_count,
                        f"Semantic parse: page {page_idx + 1}/{end_idx}",
                    )

            context.body_html = "\n\n".join(page_sections)
            context.stats.page_count = end_idx - start_idx
            return context

    @staticmethod
    def _estimate_body_font_size(doc, start_idx: int, end_idx: int) -> float:
        sample_end = min(end_idx, start_idx + 15)
        counts: Counter[float] = Counter()
        for idx in range(start_idx, sample_end):
            page_dict = doc[idx].get_text("dict")
            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        text = (span.get("text") or "").strip()
                        if text:
                            size = round(float(span.get("size", 11.0)), 1)
                            counts[size] += len(text)
        if not counts:
            return 11.0
        return counts.most_common(1)[0][0]

    @staticmethod
    def _inside_any_bbox(
        bbox: tuple[float, float, float, float],
        containers: list[tuple[float, float, float, float]],
    ) -> bool:
        cx = (bbox[0] + bbox[2]) * 0.5
        cy = (bbox[1] + bbox[3]) * 0.5
        for c in containers:
            if c[0] - 2 <= cx <= c[2] + 2 and c[1] - 2 <= cy <= c[3] + 2:
                return True
        return False

    @staticmethod
    def _mime_from_ext(ext: str) -> str:
        mapping = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
            "webp": "image/webp",
            "gif": "image/gif",
            "bmp": "image/bmp",
        }
        return mapping.get(ext, "image/png")

    def _render_text_block(
        self, block: dict, body_size: float
    ) -> tuple[str, str | None]:
        lines = block.get("lines", [])
        if not lines:
            return ("", None)

        weighted_size = 0.0
        total_chars = 0
        bold_chars = 0
        line_fragments: list[str] = []
        plain_lines: list[str] = []

        for line in lines:
            span_fragments: list[str] = []
            plain_parts: list[str] = []
            for span in line.get("spans", []):
                raw = span.get("text") or ""
                if not raw:
                    continue
                size = float(span.get("size", body_size))
                flags = int(span.get("flags", 0))
                font_name = (span.get("font") or "").lower()
                is_bold = bool(flags & 16) or "bold" in font_name
                is_italic = bool(flags & 2) or "italic" in font_name or "oblique" in font_name
                is_mono = any(h in font_name for h in _MONO_HINTS)

                stripped_len = len(raw.strip())
                if stripped_len:
                    weighted_size += size * stripped_len
                    total_chars += stripped_len
                    if is_bold:
                        bold_chars += stripped_len

                escaped = html.escape(raw)
                if is_mono:
                    escaped = f"<code>{escaped}</code>"
                if is_bold:
                    escaped = f"<strong>{escaped}</strong>"
                if is_italic:
                    escaped = f"<em>{escaped}</em>"

                span_fragments.append(escaped)
                plain_parts.append(raw)

            joined_plain = "".join(plain_parts).strip()
            if joined_plain:
                plain_lines.append(joined_plain)
                line_fragments.append("".join(span_fragments).strip())

        if total_chars == 0 or not line_fragments:
            return ("", None)

        avg_size = weighted_size / total_chars
        is_mostly_bold = (bold_chars / total_chars) >= 0.75
        plain_text = " ".join(plain_lines)
        rich_text = " ".join(line_fragments)

        # Heading inference based on font-size ratio vs dominant body font
        if total_chars <= 180 and len(plain_lines) <= 3:
            ratio = avg_size / max(body_size, 1.0)
            if ratio >= 1.65:
                return (f"<h1>{html.escape(plain_text)}</h1>", None)
            if ratio >= 1.35:
                return (f"<h2>{html.escape(plain_text)}</h2>", None)
            if ratio >= 1.16 or (ratio >= 1.06 and is_mostly_bold):
                return (f"<h3>{html.escape(plain_text)}</h3>", None)

        # Bullet / numbered list detection
        bullet_match = _BULLET_RE.match(plain_text)
        if bullet_match:
            return (f"<li>{html.escape(bullet_match.group(1))}</li>", "ul")

        ordered_match = _ORDERED_RE.match(plain_text)
        if ordered_match and total_chars < 300:
            return (f"<li>{html.escape(ordered_match.group(1))}</li>", "ol")

        return (f"<p>{rich_text}</p>", None)

    @staticmethod
    def _render_table_html(rows: list[list[str | None]]) -> str:
        lines = ['  <div class="table-wrap">', '    <table class="doc-table">']
        header = rows[0]
        lines.append("      <thead><tr>")
        for cell in header:
            val = html.escape((cell or "").strip().replace("\n", " "))
            lines.append(f"        <th>{val}</th>")
        lines.append("      </tr></thead>")

        lines.append("      <tbody>")
        for row in rows[1:]:
            lines.append("        <tr>")
            for cell in row:
                val = html.escape((cell or "").strip().replace("\n", "<br>"))
                lines.append(f"          <td>{val}</td>")
            lines.append("        </tr>")
        lines.append("      </tbody>")
        lines.append("    </table>")
        lines.append("  </div>")
        return "\n".join(lines)
