"""Centralizes an ordered collection of HTML files into a unified HTML5 document."""

from __future__ import annotations

import html
from pathlib import Path
import re

from pdf2html.domain.models import HtmlSourceItem, HtmlToPdfOptions

_STYLE_RE = re.compile(r"<style[^>]*>(.*?)</style>", re.IGNORECASE | re.DOTALL)
_BODY_RE = re.compile(r"<body[^>]*>(.*?)</body>", re.IGNORECASE | re.DOTALL)
_HEAD_RE = re.compile(r"<head[^>]*>.*?</head>", re.IGNORECASE | re.DOTALL)
_SCRIPT_RE = re.compile(r"<script[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_REL_ATTR_RE = re.compile(
    r"""(?P<attr>\b(?:src|href)\s*=\s*["'])(?P<val>[^"']+)(?P<quote>["'])""",
    re.IGNORECASE,
)


def _rewrite_relative_urls(fragment: str, base_dir: Path) -> str:
    """Rewrite local relative src/href links into absolute file:// URIs."""

    def _replace(match: re.Match[str]) -> str:
        val = match.group("val").strip()
        lower = val.lower()
        if (
            not val
            or val.startswith("#")
            or lower.startswith(("http://", "https://", "data:", "mailto:", "file:", "javascript:"))
        ):
            return match.group(0)
        candidate = (base_dir / val).resolve()
        if candidate.exists():
            return f'{match.group("attr")}{candidate.as_uri()}{match.group("quote")}'
        return match.group(0)

    return _REL_ATTR_RE.sub(_replace, fragment)


class HtmlCentralizer:
    """Builder that merges ordered HTML files into one clean centralized HTML5 bundle."""

    @classmethod
    def build_cover_html(
        cls, items: list[HtmlSourceItem], options: HtmlToPdfOptions
    ) -> str:
        """Build a standalone cover page HTML with document title and ordered index."""
        title = html.escape(options.document_title or "Compiled HTML Collection")
        author = html.escape(options.document_author or "Pdf2Html Studio")
        rows = []
        for idx, item in enumerate(items, start=1):
            label = html.escape(item.display_title)
            sub = html.escape(item.relative_path or item.filename)
            rows.append(
                "<tr>"
                f'<td class="cov-idx">{idx:02d}</td>'
                f'<td class="cov-name">{label}</td>'
                f'<td class="cov-file">{sub}</td>'
                "</tr>"
            )

        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n<head>\n<meta charset="UTF-8">\n'
            f"<title>{title}</title>\n"
            "<style>\n"
            "body { font-family: 'Segoe UI', Arial, sans-serif; color: #0f172a; "
            "margin: 0; padding: 32px; line-height: 1.5; }\n"
            ".cover-hero { border-bottom: 3px solid #2563eb; padding-bottom: 16px; margin-bottom: 22px; }\n"
            ".cover-kicker { font-size: 11px; text-transform: uppercase; letter-spacing: 0.12em; "
            "color: #2563eb; font-weight: 700; margin-bottom: 8px; }\n"
            "h1 { margin: 0 0 8px; font-size: 26px; color: #0f172a; }\n"
            ".cover-meta { font-size: 13px; color: #475569; }\n"
            "h2 { font-size: 14px; text-transform: uppercase; letter-spacing: 0.08em; "
            "color: #334155; margin: 20px 0 10px; }\n"
            "table.cover-toc { width: 100%; border-collapse: collapse; font-size: 12.5px; }\n"
            "table.cover-toc th { text-align: left; font-size: 11px; text-transform: uppercase; "
            "color: #475569; border-bottom: 1.5px solid #cbd5e1; padding: 6px 8px; }\n"
            "table.cover-toc td { padding: 7px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }\n"
            ".cov-idx { font-weight: 700; color: #2563eb; width: 36px; }\n"
            ".cov-name { font-weight: 600; color: #0f172a; }\n"
            ".cov-file { color: #64748b; font-size: 11.5px; text-align: right; }\n"
            "</style>\n</head>\n<body>\n"
            '<div class="cover-hero">\n'
            '  <div class="cover-kicker">Centralized Document Bundle</div>\n'
            f"  <h1>{title}</h1>\n"
            f'  <div class="cover-meta">{len(items)} HTML document(s) &bull; Prepared by {author}</div>\n'
            "</div>\n"
            "<h2>Document Order</h2>\n"
            '<table class="cover-toc">\n'
            "  <thead><tr><th>#</th><th>Title</th><th style='text-align:right;'>Source File</th></tr></thead>\n"
            f'  <tbody>\n{"".join(rows)}\n  </tbody>\n'
            "</table>\n"
            "</body>\n</html>\n"
        )

    @classmethod
    def build_centralized_html(
        cls,
        items: list[HtmlSourceItem],
        options: HtmlToPdfOptions,
        *,
        for_preview: bool = False,
    ) -> str:
        """Merge all ordered HTML items into one unified HTML5 document."""
        title = html.escape(options.document_title or "Compiled HTML Collection")
        collected_styles: list[str] = []
        sections: list[str] = []

        if options.include_cover_page and items:
            cover_rows = "".join(
                f'<li><a href="#doc-{idx}"><strong>{idx:02d}.</strong> '
                f"{html.escape(it.display_title)}</a> "
                f'<span class="toc-sub">({html.escape(it.relative_path or it.filename)})</span></li>'
                for idx, it in enumerate(items, start=1)
            )
            sections.append(
                '<section class="centralized-cover">\n'
                f"  <h1>{title}</h1>\n"
                f'  <p class="centralized-subtitle">{len(items)} ordered HTML document(s)</p>\n'
                f'  <ol class="centralized-toc">{cover_rows}</ol>\n'
                "</section>"
            )

        for idx, item in enumerate(items, start=1):
            try:
                raw_html = item.source_path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                raw_html = f"<p><em>Could not read {html.escape(item.filename)}: {html.escape(str(exc))}</em></p>"

            raw_no_script = _SCRIPT_RE.sub("", raw_html)
            for style_match in _STYLE_RE.finditer(raw_no_script):
                css = style_match.group(1).strip()
                if css and css not in collected_styles:
                    collected_styles.append(css)

            body_match = _BODY_RE.search(raw_no_script)
            if body_match:
                body_inner = body_match.group(1).strip()
            else:
                body_inner = _HEAD_RE.sub("", raw_no_script).strip()

            body_inner = _rewrite_relative_urls(body_inner, item.source_path.parent)
            break_class = (
                "centralized-section page-break"
                if options.page_break_between_files
                else "centralized-section"
            )
            banner = (
                f'<div class="centralized-doc-banner">#{idx:02d} &bull; '
                f"{html.escape(item.display_title)} "
                f"<span>({html.escape(item.relative_path or item.filename)})</span></div>\n"
                if for_preview
                else ""
            )
            sections.append(
                f'<section class="{break_class}" id="doc-{idx}">\n'
                f"{banner}{body_inner}\n"
                "</section>"
            )

        base_css = """
body {
  font-family: "Segoe UI", Arial, sans-serif;
  line-height: 1.6;
  color: #0f172a;
  background: #ffffff;
  margin: 0;
  padding: 20px;
}
.centralized-cover {
  padding: 28px 24px;
  border-bottom: 2px solid #cbd5e1;
  margin-bottom: 24px;
  page-break-after: always;
  break-after: page;
}
.centralized-subtitle { color: #475569; margin-top: 0; }
.centralized-toc { padding-left: 20px; }
.centralized-toc li { margin: 6px 0; }
.toc-sub { color: #64748b; font-size: 0.9em; }
.centralized-section { margin-bottom: 24px; }
.centralized-section.page-break + .centralized-section.page-break {
  page-break-before: always;
  break-before: page;
}
.centralized-doc-banner {
  background: #eff6ff;
  border-left: 4px solid #2563eb;
  color: #1e3a8a;
  font-size: 12px;
  font-weight: 700;
  padding: 6px 12px;
  border-radius: 4px;
  margin: 12px 0 14px;
}
.centralized-doc-banner span { font-weight: 400; color: #475569; }
img { max-width: 100%; height: auto; }
@media print {
  .centralized-doc-banner { display: none; }
}
"""
        styles_html = f"<style>\n{base_css}\n</style>\n" + "\n".join(
            f"<style>\n{s}\n</style>" for s in collected_styles
        )
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n<head>\n<meta charset="UTF-8">\n'
            f"<title>{title}</title>\n"
            f"{styles_html}\n"
            "</head>\n<body>\n"
            + "\n\n".join(sections)
            + "\n</body>\n</html>\n"
        )
