"""CSS Theme Injector post-processor with curated responsive document themes."""

from __future__ import annotations

from pdf2html.domain.interfaces import CancellationToken, IPostProcessor
from pdf2html.domain.models import ConversionContext, ProcessorMetadata

THEMES: dict[str, tuple[str, str]] = {
    "modern_light": (
        "Modern Light",
        """
:root {
  --bg: #f8fafc;
  --surface: #ffffff;
  --text: #0f172a;
  --muted: #475569;
  --accent: #2563eb;
  --border: #e2e8f0;
  --code-bg: #f1f5f9;
  --font-body: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
  --font-heading: "Inter", "Segoe UI", -apple-system, sans-serif;
}
""",
    ),
    "editorial_serif": (
        "Editorial Serif",
        """
:root {
  --bg: #faf7f2;
  --surface: #fffdf9;
  --text: #1c1917;
  --muted: #57534e;
  --accent: #b45309;
  --border: #e7e5e4;
  --code-bg: #f5f5f4;
  --font-body: Georgia, "Times New Roman", serif;
  --font-heading: "Segoe UI", Georgia, serif;
}
""",
    ),
    "midnight_dark": (
        "Midnight Dark",
        """
:root {
  --bg: #0b1120;
  --surface: #111827;
  --text: #e2e8f0;
  --muted: #94a3b8;
  --accent: #60a5fa;
  --border: #1e293b;
  --code-bg: #1e293b;
  --font-body: "Inter", "Segoe UI", -apple-system, sans-serif;
  --font-heading: "Inter", "Segoe UI", -apple-system, sans-serif;
}
""",
    ),
    "print_clean": (
        "Clean Print / Paper",
        """
:root {
  --bg: #ffffff;
  --surface: #ffffff;
  --text: #111111;
  --muted: #555555;
  --accent: #111111;
  --border: #d4d4d4;
  --code-bg: #f4f4f5;
  --font-body: "Segoe UI", Arial, sans-serif;
  --font-heading: "Segoe UI", Arial, sans-serif;
}
""",
    ),
}

_BASE_LAYOUT_CSS = """
*, *::before, *::after { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--font-body);
  line-height: 1.7;
  font-size: 16px;
  -webkit-font-smoothing: antialiased;
}
.doc-shell {
  display: flex;
  min-height: 100vh;
}
.doc-sidebar {
  width: 270px;
  flex-shrink: 0;
  position: sticky;
  top: 0;
  height: 100vh;
  overflow-y: auto;
  padding: 24px 18px;
  background: var(--surface);
  border-right: 1px solid var(--border);
}
.toc-title {
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted);
  margin-bottom: 12px;
}
.toc-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.toc-item a {
  display: block;
  padding: 5px 8px;
  border-radius: 6px;
  color: var(--muted);
  text-decoration: none;
  font-size: 13.5px;
  line-height: 1.4;
  transition: background 0.15s ease, color 0.15s ease;
}
.toc-item a:hover {
  background: var(--code-bg);
  color: var(--accent);
}
.toc-level-2 { padding-left: 12px; }
.toc-level-3 { padding-left: 24px; font-size: 12.5px; }
.toc-level-4 { padding-left: 34px; font-size: 12px; }
.doc-main {
  flex: 1;
  min-width: 0;
  padding: 36px clamp(16px, 4vw, 56px);
}
.doc-content {
  max-width: 900px;
  margin: 0 auto;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: clamp(24px, 4vw, 48px);
  box-shadow: 0 4px 24px rgba(15, 23, 42, 0.06);
}
.pdf-page + .pdf-page {
  margin-top: 32px;
  padding-top: 28px;
  border-top: 1px dashed var(--border);
}
.page-marker {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--accent);
  background: var(--code-bg);
  padding: 3px 10px;
  border-radius: 999px;
  margin-bottom: 14px;
}
h1, h2, h3, h4 {
  font-family: var(--font-heading);
  line-height: 1.3;
  margin: 1.4em 0 0.6em;
  color: var(--text);
}
h1 { font-size: 2rem; border-bottom: 2px solid var(--border); padding-bottom: 0.35em; }
h2 { font-size: 1.45rem; }
h3 { font-size: 1.15rem; }
p { margin: 0 0 1em; }
ul, ol { margin: 0 0 1.1em; padding-left: 1.6em; }
li { margin-bottom: 0.35em; }
code {
  font-family: "Cascadia Code", "Fira Code", Consolas, monospace;
  background: var(--code-bg);
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 0.9em;
}
.doc-figure {
  margin: 1.5em 0;
  text-align: center;
}
.doc-figure img {
  max-width: 100%;
  height: auto;
  border-radius: 8px;
  border: 1px solid var(--border);
}
.table-wrap {
  overflow-x: auto;
  margin: 1.4em 0;
}
.doc-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.94rem;
}
.doc-table th, .doc-table td {
  border: 1px solid var(--border);
  padding: 9px 12px;
  text-align: left;
  vertical-align: top;
}
.doc-table thead th {
  background: var(--code-bg);
  font-weight: 600;
}
.doc-footer {
  max-width: 900px;
  margin: 20px auto 0;
  font-size: 12.5px;
  color: var(--muted);
  text-align: center;
}
@media (max-width: 900px) {
  .doc-shell { flex-direction: column; }
  .doc-sidebar {
    position: static;
    width: 100%;
    height: auto;
    border-right: none;
    border-bottom: 1px solid var(--border);
  }
}
@media print {
  .doc-sidebar { display: none; }
  .doc-content { border: none; box-shadow: none; padding: 0; max-width: 100%; }
}
"""


class ThemeInjectorProcessor(IPostProcessor):
    """Injects responsive CSS3 typography and layout styling for the selected theme."""

    @property
    def metadata(self) -> ProcessorMetadata:
        return ProcessorMetadata(
            key="theme_injector",
            name="Responsive CSS3 Theme Injector",
            description=(
                "Styles output HTML with curated light, dark, serif, or print-ready "
                "CSS3 themes."
            ),
            default_order=30,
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

        theme_key = context.options.theme
        _, theme_vars = THEMES.get(theme_key, THEMES["modern_light"])
        context.head_styles.insert(0, theme_vars.strip() + "\n" + _BASE_LAYOUT_CSS.strip())
        return context
