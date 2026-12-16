"""Builder Pattern for assembling standards-compliant HTML5 documents."""

from __future__ import annotations

import html

from pdf2html.domain.models import ConversionContext


class HtmlDocumentBuilder:
    """Composes a complete HTML5 document from a ConversionContext."""

    def __init__(self, context: ConversionContext) -> None:
        self._ctx = context

    def build(self) -> str:
        title = html.escape(
            self._ctx.title
            or self._ctx.metadata.title
            or self._ctx.source_path.stem
        )

        meta_lines: list[str] = [
            '  <meta charset="UTF-8">',
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0">',
            '  <meta name="generator" content="Pdf2Html Studio">',
        ]
        if self._ctx.metadata.author:
            meta_lines.append(
                f'  <meta name="author" content="{html.escape(self._ctx.metadata.author)}">'
            )
        if self._ctx.metadata.subject:
            meta_lines.append(
                f'  <meta name="description" content="{html.escape(self._ctx.metadata.subject)}">'
            )
        for tag in self._ctx.head_tags:
            meta_lines.append(f"  {tag}")

        style_blocks = "\n".join(
            f"  <style>\n{css}\n  </style>" for css in self._ctx.head_styles if css.strip()
        )
        script_blocks = "\n".join(
            f"  <script>\n{js}\n  </script>" for js in self._ctx.scripts if js.strip()
        )

        has_sidebar = bool(self._ctx.sidebar_html.strip())
        layout_class = "doc-shell has-sidebar" if has_sidebar else "doc-shell"

        sidebar_section = (
            f'    <aside class="doc-sidebar" aria-label="Table of Contents">\n'
            f"{self._ctx.sidebar_html}\n"
            f"    </aside>\n"
            if has_sidebar
            else ""
        )
        footer_section = (
            f'    <footer class="doc-footer">\n{self._ctx.footer_html}\n    </footer>\n'
            if self._ctx.footer_html.strip()
            else ""
        )

        parts = [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            *meta_lines,
            f"  <title>{title}</title>",
            style_blocks,
            "</head>",
            f'<body data-theme="{html.escape(self._ctx.options.theme)}">',
            f'  <div class="{layout_class}">',
            sidebar_section.rstrip("\n"),
            '    <main class="doc-main">',
            '      <article class="doc-content">',
            self._ctx.body_html,
            "      </article>",
            footer_section.rstrip("\n"),
            "    </main>",
            "  </div>",
            script_blocks,
            "</body>",
            "</html>",
        ]
        return "\n".join(p for p in parts if p != "")
