"""Comprehensive test suite for HTML Folder -> Centralized Single Ordered PDF."""

from __future__ import annotations

import os
from pathlib import Path
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from pdf2html.application.commands import BuildOrderedPdfCommand
from pdf2html.application.html_centralizer import HtmlCentralizer
from pdf2html.application.html_ordering import HtmlFolderScanner, sort_html_items
from pdf2html.bootstrap import create_container
from pdf2html.domain.events import HtmlToPdfCompletedEvent
from pdf2html.domain.models import (
    ConversionOptions,
    HtmlSortMode,
    HtmlToPdfOptions,
    HtmlToPdfResult,
    PageOrientation,
    PageSizePreset,
)
from pdf2html.presentation.viewmodels.html_to_pdf_viewmodel import HtmlToPdfViewModel
from conftest import _make_tiny_png


# ── Case 1: Deep nested folders, hidden files & non-HTML filtering ────────────


def test_case_01_nested_folders_ignore_hidden_and_non_html(tmp_path: Path) -> None:
    root = tmp_path / "manual"
    (root / "01_intro").mkdir(parents=True)
    (root / "02_core").mkdir(parents=True)
    (root / "10_final").mkdir(parents=True)
    (root / ".hidden").mkdir(parents=True)

    files = {
        "01_intro/part10.html": "<h1>Intro Part 10</h1>",
        "01_intro/part2.html": "<h1>Intro Part 2</h1>",
        "01_intro/part1.html": "<h1>Intro Part 1</h1>",
        "02_core/sec2.html": "<h1>Core Sec 2</h1>",
        "02_core/sec10.html": "<h1>Core Sec 10</h1>",
        "02_core/sec1.html": "<h1>Core Sec 1</h1>",
        "10_final/end.htm": "<h1>Final End</h1>",
        ".hidden/secret.html": "<h1>MUST BE IGNORED</h1>",
        "01_intro/readme.txt": "Not HTML",
        "02_core/data.json": '{"not": "html"}',
    }
    for rel, content in files.items():
        (root / rel).write_text(
            f"<html><head><title>{rel}</title></head><body>{content}</body></html>",
            encoding="utf-8",
        )

    items = HtmlFolderScanner.scan_paths(
        [root], recursive=True, sort_mode=HtmlSortMode.NATURAL
    )
    expected_rel = [
        "01_intro/part1.html",
        "01_intro/part2.html",
        "01_intro/part10.html",
        "02_core/sec1.html",
        "02_core/sec2.html",
        "02_core/sec10.html",
        "10_final/end.htm",
    ]
    assert [it.relative_path for it in items] == expected_rel

    container = create_container()
    out_pdf = tmp_path / "nested_ordered.pdf"
    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    res = strategy.compile_to_pdf(
        items,
        HtmlToPdfOptions(strategy_key="pymupdf_story", include_cover_page=False),
        out_pdf,
    )
    assert res.total_pages == 7
    with pymupdf.open(str(out_pdf)) as doc:
        assert "Intro Part 1" in doc[0].get_text("text")
        assert "Intro Part 2" in doc[1].get_text("text")
        assert "Intro Part 10" in doc[2].get_text("text")
        assert "Core Sec 1" in doc[3].get_text("text")
        assert "Core Sec 2" in doc[4].get_text("text")
        assert "Core Sec 10" in doc[5].get_text("text")
        assert "Final End" in doc[6].get_text("text")
        full = "\n".join(p.get_text("text") for p in doc)
        assert "MUST BE IGNORED" not in full
    container.worker_manager.shutdown(wait=True)


# ── Case 2: All 6 sorting modes + manual drag/up/down reordering ──────────────


def test_case_02_all_sorting_modes_and_manual_reorder(tmp_path: Path) -> None:
    folder = tmp_path / "sorted_html"
    folder.mkdir()
    names = ["item2.html", "item10.html", "item1.html"]
    mtimes = [1_700_000_300, 1_700_000_100, 1_700_000_200]
    for name, ts in zip(names, mtimes):
        f = folder / name
        f.write_text(f"<html><body><p>{name}</p></body></html>", encoding="utf-8")
        os.utime(f, (ts, ts))

    items = HtmlFolderScanner.scan_paths([folder], sort_mode=HtmlSortMode.NATURAL)
    assert [i.filename for i in items] == ["item1.html", "item2.html", "item10.html"]

    assert [i.filename for i in sort_html_items(items, HtmlSortMode.NAME_ASC)] == [
        "item1.html",
        "item10.html",
        "item2.html",
    ]
    assert [i.filename for i in sort_html_items(items, HtmlSortMode.NAME_DESC)] == [
        "item2.html",
        "item10.html",
        "item1.html",
    ]
    assert [i.filename for i in sort_html_items(items, HtmlSortMode.MODIFIED_ASC)] == [
        "item10.html",
        "item1.html",
        "item2.html",
    ]
    assert [i.filename for i in sort_html_items(items, HtmlSortMode.MODIFIED_DESC)] == [
        "item2.html",
        "item1.html",
        "item10.html",
    ]

    # ViewModel manual move_item, move_item_to_edge, and drag reorder_by_ids
    _app = QApplication.instance() or QApplication([])
    container = create_container()
    vm = HtmlToPdfViewModel(
        container.registry, container.event_bus, container.worker_manager
    )
    vm.import_paths([folder])
    assert [i.filename for i in vm.items] == ["item1.html", "item2.html", "item10.html"]

    # Move item1 down by 1 -> [item2, item1, item10]
    vm.move_item(vm.items[0].item_id, 1)
    assert vm.options.sort_mode == HtmlSortMode.MANUAL
    assert [i.filename for i in vm.items] == ["item2.html", "item1.html", "item10.html"]

    # Move item2 to bottom -> [item1, item10, item2]
    vm.move_item_to_edge(vm.items[0].item_id, to_top=False)
    assert [i.filename for i in vm.items] == ["item1.html", "item10.html", "item2.html"]

    # Simulate drag-and-drop reorder to reverse order
    reversed_ids = [it.item_id for it in reversed(vm.items)]
    vm.reorder_by_ids(reversed_ids)
    assert [i.filename for i in vm.items] == ["item2.html", "item10.html", "item1.html"]

    vm.shutdown()
    container.worker_manager.shutdown(wait=True)


# ── Case 3: Selective include / exclude checkboxes ────────────────────────────


def test_case_03_selective_include_exclude_items(tmp_path: Path) -> None:
    folder = tmp_path / "selective"
    folder.mkdir()
    for i in range(1, 6):
        (folder / f"doc{i}.html").write_text(
            f"<html><head><title>Doc {i}</title></head><body><h1>Document {i}</h1></body></html>",
            encoding="utf-8",
        )

    app = QApplication.instance() or QApplication([])
    container = create_container()
    vm = HtmlToPdfViewModel(
        container.registry, container.event_bus, container.worker_manager
    )
    vm.import_paths([folder])
    # Uncheck doc2 and doc4
    vm.set_item_included(vm.items[1].item_id, False)
    vm.set_item_included(vm.items[3].item_id, False)
    assert [i.filename for i in vm.included_items] == ["doc1.html", "doc3.html", "doc5.html"]

    results: list[HtmlToPdfResult] = []
    vm.build_completed.connect(results.append)
    out_pdf = tmp_path / "filtered.pdf"
    vm.update_options(strategy_key="pymupdf_story", include_cover_page=False)
    vm.build_pdf(out_pdf)

    deadline = time.monotonic() + 10.0
    while not results and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)

    assert len(results) == 1
    assert results[0].source_files_count == 3
    assert results[0].total_pages == 3
    with pymupdf.open(str(out_pdf)) as doc:
        assert "Document 1" in doc[0].get_text("text")
        assert "Document 3" in doc[1].get_text("text")
        assert "Document 5" in doc[2].get_text("text")
        assert [t[1] for t in doc.get_toc()] == ["Doc 1", "Doc 3", "Doc 5"]

    vm.shutdown()
    container.worker_manager.shutdown(wait=True)


# ── Case 4: Paper sizes & orientations matrix ─────────────────────────────────


@pytest.mark.parametrize(
    ("preset", "orientation", "expected_w", "expected_h"),
    [
        (PageSizePreset.A4, PageOrientation.PORTRAIT, 595.28, 841.89),
        (PageSizePreset.A4, PageOrientation.LANDSCAPE, 841.89, 595.28),
        (PageSizePreset.LETTER, PageOrientation.PORTRAIT, 612.0, 792.0),
        (PageSizePreset.LEGAL, PageOrientation.PORTRAIT, 612.0, 1008.0),
        (PageSizePreset.A3, PageOrientation.LANDSCAPE, 1190.55, 841.89),
    ],
)
def test_case_04_paper_sizes_and_orientations(
    tmp_path: Path,
    preset: PageSizePreset,
    orientation: PageOrientation,
    expected_w: float,
    expected_h: float,
) -> None:
    src = tmp_path / "page.html"
    src.write_text("<html><body><h1>Paper Test</h1></body></html>", encoding="utf-8")
    items = HtmlFolderScanner.scan_paths([src])

    container = create_container()
    out_pdf = tmp_path / f"{preset.value}_{orientation.value}.pdf"
    opts = HtmlToPdfOptions(
        strategy_key="pymupdf_story",
        page_size=preset,
        orientation=orientation,
        margin_mm=10.0,
    )
    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    strategy.compile_to_pdf(items, opts, out_pdf)

    with pymupdf.open(str(out_pdf)) as doc:
        rect = doc[0].rect
        assert abs(rect.width - expected_w) < 1.5
        assert abs(rect.height - expected_h) < 1.5

    container.worker_manager.shutdown(wait=True)


# ── Case 5: Rich HTML (tables, lists, code, local & inline base64 images) ─────


def test_case_05_rich_html_tables_code_and_images(tmp_path: Path) -> None:
    import base64

    folder = tmp_path / "rich_docs"
    (folder / "assets").mkdir(parents=True)
    png_bytes = _make_tiny_png(16, 16)
    (folder / "assets" / "chart.png").write_bytes(png_bytes)
    b64_png = base64.b64encode(png_bytes).decode("ascii")

    (folder / "01_report.html").write_text(
        f"""<!DOCTYPE html>
<html>
<head>
  <title>Quarterly Report</title>
  <style>table {{ border: 1px solid #333; }} th {{ background: #eee; }}</style>
</head>
<body>
  <h1>Quarterly Metrics</h1>
  <table>
    <thead><tr><th>Metric</th><th>Value</th></tr></thead>
    <tbody>
      <tr><td>Latency</td><td>12ms</td></tr>
      <tr><td>Throughput</td><td>950 req/s</td></tr>
    </tbody>
  </table>
  <ul><li>Item Alpha</li><li>Item Beta</li></ul>
  <pre><code>def hello(): return 42</code></pre>
  <p>Relative asset:</p>
  <img src="assets/chart.png" width="40" height="40">
  <p>Inline asset:</p>
  <img src="data:image/png;base64,{b64_png}" width="40" height="40">
  <a href="https://example.com">External Link</a>
  <a href="#top">Internal Anchor</a>
</body>
</html>""",
        encoding="utf-8",
    )

    items = HtmlFolderScanner.scan_paths([folder])
    centralized = HtmlCentralizer.build_centralized_html(
        items, HtmlToPdfOptions(), for_preview=False
    )
    # Relative image rewritten to file:// while external URL, data URI, and #anchor stay intact
    assert "file://" in centralized
    assert "data:image/png;base64," in centralized
    assert 'href="https://example.com"' in centralized
    assert 'href="#top"' in centralized

    container = create_container()
    out_pdf = tmp_path / "rich_output.pdf"
    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    strategy.compile_to_pdf(
        items,
        HtmlToPdfOptions(strategy_key="pymupdf_story"),
        out_pdf,
    )
    with pymupdf.open(str(out_pdf)) as doc:
        txt = doc[0].get_text("text")
        assert "Quarterly Metrics" in txt
        assert "Throughput" in txt
        assert "950 req/s" in txt
        assert "Item Alpha" in txt
        assert len(doc[0].get_images()) >= 1

    container.worker_manager.shutdown(wait=True)


# ── Case 6: Unicode, missing <title>, fragment HTML, empty file, escaping ─────


def test_case_06_edge_cases_unicode_fragments_empty_and_escaping(tmp_path: Path) -> None:
    folder = tmp_path / "edge_html"
    folder.mkdir()

    (folder / "01_fragment.html").write_text(
        "<h2>No Html Or Body Wrapper</h2><p>Ampersand &amp; Quotes &lt;ok&gt;</p>",
        encoding="utf-8",
    )
    (folder / "02_special_title.html").write_text(
        "<html><head><title>R&amp;D &lt;2026&gt; Report</title></head>"
        "<body><h1>Unicode &amp; Symbols: Café • Naïve</h1></body></html>",
        encoding="utf-8",
    )
    (folder / "03_empty.html").write_text("", encoding="utf-8")

    items = HtmlFolderScanner.scan_paths([folder], sort_mode=HtmlSortMode.NATURAL)
    assert items[0].title == ""
    assert items[0].display_title == "01_fragment"
    assert items[1].title == "R&D <2026> Report"

    container = create_container()
    out_pdf = tmp_path / "edge_cases.pdf"
    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    res = strategy.compile_to_pdf(
        items,
        HtmlToPdfOptions(
            strategy_key="pymupdf_story",
            document_title="Edge & Special <Cases>",
            include_cover_page=True,
            add_bookmarks=True,
        ),
        out_pdf,
    )
    assert out_pdf.exists()
    assert res.total_pages >= 3
    with pymupdf.open(str(out_pdf)) as doc:
        all_text = " ".join(" ".join(p.get_text("text").split()) for p in doc)
        assert "No Html Or Body Wrapper" in all_text
        assert "R&D <2026> Report" in all_text
        assert "Unicode & Symbols: Café • Naïve" in all_text
        assert [t[1] for t in doc.get_toc()] == [
            "Edge & Special <Cases>",
            "01_fragment",
            "R&D <2026> Report",
            "03_empty",
        ]

    container.worker_manager.shutdown(wait=True)


# ── Case 7: Multi-page HTML overflow & accurate bookmark page offsets ─────────


def test_case_07_multipage_html_overflow_accurate_bookmark_offsets(tmp_path: Path) -> None:
    folder = tmp_path / "long_chapters"
    folder.mkdir()

    long_paragraphs = "".join(
        f"<p>Paragraph {i}: Lorem ipsum dolor sit amet, consectetur adipiscing elit. "
        "Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. "
        "Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris.</p>"
        for i in range(1, 95)
    )
    (folder / "01_long.html").write_text(
        f"<html><head><title>Long First Chapter</title></head>"
        f"<body><h1>Long First Chapter</h1>{long_paragraphs}</body></html>",
        encoding="utf-8",
    )
    (folder / "02_after.html").write_text(
        "<html><head><title>Second Chapter After Overflow</title></head>"
        "<body><h1>Second Chapter Starts Here</h1><p>Short ending.</p></body></html>",
        encoding="utf-8",
    )

    items = HtmlFolderScanner.scan_paths([folder], sort_mode=HtmlSortMode.NATURAL)
    container = create_container()
    out_pdf = tmp_path / "multipage_offsets.pdf"
    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    res = strategy.compile_to_pdf(
        items,
        HtmlToPdfOptions(
            strategy_key="pymupdf_story",
            include_cover_page=False,
            add_bookmarks=True,
            add_page_numbers=True,
        ),
        out_pdf,
    )

    assert res.total_pages >= 3
    with pymupdf.open(str(out_pdf)) as doc:
        toc = doc.get_toc()
        assert len(toc) == 2
        assert toc[0][1] == "Long First Chapter"
        assert toc[0][2] == 1
        second_start_page = toc[1][2]
        assert second_start_page >= 3
        # Verify the bookmark points to the EXACT page containing Chapter 2!
        assert "Second Chapter Starts Here" in doc[second_start_page - 1].get_text("text")
        assert f"Page {res.total_pages} / {res.total_pages}" in doc[-1].get_text("text")

    container.worker_manager.shutdown(wait=True)


# ── Case 8: Duplicate import deduplication & incremental folder merging ───────


def test_case_08_deduplication_and_incremental_import(tmp_path: Path) -> None:
    dir_a = tmp_path / "folder_a"
    dir_b = tmp_path / "folder_b"
    dir_a.mkdir()
    dir_b.mkdir()
    (dir_a / "a1.html").write_text("<h1>A1</h1>", encoding="utf-8")
    (dir_a / "a2.html").write_text("<h1>A2</h1>", encoding="utf-8")
    (dir_b / "b1.html").write_text("<h1>B1</h1>", encoding="utf-8")

    _app = QApplication.instance() or QApplication([])
    container = create_container()
    vm = HtmlToPdfViewModel(
        container.registry, container.event_bus, container.worker_manager
    )

    first = vm.import_paths([dir_a])
    assert len(first) == 2
    # Re-importing dir_a should add 0 duplicates
    dup = vm.import_paths([dir_a])
    assert len(dup) == 0
    assert len(vm.items) == 2
    # Importing dir_b adds only b1
    second = vm.import_paths([dir_b])
    assert len(second) == 1
    assert [i.filename for i in vm.items] == ["a1.html", "a2.html", "b1.html"]

    vm.shutdown()
    container.worker_manager.shutdown(wait=True)


# ── Case 9: Plugin extensibility for custom IHtmlToPdfStrategy ────────────────


def test_case_09_custom_html_to_pdf_plugin_strategy(
    sample_html_folder: Path, tmp_path: Path
) -> None:
    plugin_dir = tmp_path / "ext_plugins"
    plugin_dir.mkdir()
    (plugin_dir / "custom_pdf_engine.py").write_text(
        """
from pathlib import Path
import pymupdf
from pdf2html.domain.interfaces import IHtmlToPdfStrategy, IPlugin, PluginContext
from pdf2html.domain.models import HtmlToPdfResult, HtmlToPdfStrategyMetadata

class StubPdfEngine(IHtmlToPdfStrategy):
    @property
    def metadata(self) -> HtmlToPdfStrategyMetadata:
        return HtmlToPdfStrategyMetadata(
            key="plugin_stub_pdf",
            name="Custom Plugin PDF Engine",
            description="Minimal test engine loaded via plugin.",
        )

    def compile_to_pdf(self, items, options, output_pdf_path, on_progress=None, cancel_token=None):
        doc = pymupdf.open()
        for idx, it in enumerate(items, start=1):
            pg = doc.new_page()
            pg.insert_text((50, 70), f"PLUGIN_ENGINE #{idx}: {it.filename}", fontsize=14)
        doc.save(str(output_pdf_path))
        total = len(doc)
        doc.close()
        return HtmlToPdfResult(
            output_pdf_path=output_pdf_path.resolve(),
            source_files_count=len(items),
            total_pages=total,
            pdf_size_bytes=output_pdf_path.stat().st_size,
            duration_ms=1.0,
            strategy_used=self.metadata.name,
        )

class CustomPdfPlugin(IPlugin):
    plugin_id = "test.custom_html_to_pdf"
    name = "Custom HTML->PDF Plugin"
    version = "1.0.0"

    def register(self, context: PluginContext) -> None:
        context.register_html_to_pdf_strategy(StubPdfEngine())
""",
        encoding="utf-8",
    )

    container = create_container(plugin_dirs=[plugin_dir])
    assert container.registry.html_to_pdf_strategies.has("plugin_stub_pdf")
    desc = next(
        d for d in container.plugin_manager.descriptors if d.plugin_id == "test.custom_html_to_pdf"
    )
    assert "plugin_stub_pdf" in desc.html_to_pdf_strategies

    items = HtmlFolderScanner.scan_paths([sample_html_folder], recursive=False)
    out_pdf = tmp_path / "plugin_out.pdf"
    done_events: list[HtmlToPdfCompletedEvent] = []
    container.event_bus.subscribe(HtmlToPdfCompletedEvent, done_events.append)

    cmd = BuildOrderedPdfCommand(
        worker_manager=container.worker_manager,
        items=items,
        options=HtmlToPdfOptions(strategy_key="plugin_stub_pdf"),
        output_pdf_path=out_pdf,
    )
    cmd.execute()

    deadline = time.monotonic() + 5.0
    while not done_events and time.monotonic() < deadline:
        time.sleep(0.02)

    assert len(done_events) == 1
    assert done_events[0].result.total_pages == 3
    with pymupdf.open(str(out_pdf)) as doc:
        assert "PLUGIN_ENGINE #1: chapter1.html" in doc[0].get_text("text")
        assert "PLUGIN_ENGINE #3: chapter10.html" in doc[2].get_text("text")

    container.worker_manager.shutdown(wait=True)


# ── Case 10: Error handling when no files are selected ────────────────────────


def test_case_10_empty_selection_emits_clean_error(tmp_path: Path) -> None:
    _app = QApplication.instance() or QApplication([])
    container = create_container()
    vm = HtmlToPdfViewModel(
        container.registry, container.event_bus, container.worker_manager
    )
    errors: list[str] = []
    vm.build_failed.connect(errors.append)

    vm.build_pdf(tmp_path / "empty.pdf")
    assert len(errors) == 1
    assert "at least one HTML" in errors[0]

    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    with pytest.raises(ValueError):
        strategy.compile_to_pdf([], HtmlToPdfOptions(), tmp_path / "empty.pdf")

    vm.shutdown()
    container.worker_manager.shutdown(wait=True)


# ── Case 11: Bidirectional round-trip (PDF -> HTML folder -> Ordered PDF) ─────


def test_case_11_bidirectional_round_trip_pdf_to_html_to_pdf(
    sample_pdf: Path, tmp_path: Path
) -> None:
    container = create_container()
    html_dir = tmp_path / "roundtrip_html"
    html_dir.mkdir()

    # Step 1: Convert page 1 and page 2 of sample_pdf to two separate HTML files
    exporter = container.registry.exporters.get("filesystem")
    for page_num in (1, 2):
        res = container.pipeline.execute(
            f"rt-{page_num}",
            sample_pdf,
            ConversionOptions(
                strategy_key="semantic_html",
                page_range=(page_num, page_num),
                embed_images=True,
            ),
        )
        exporter.export(res, html_dir / f"page_{page_num}.html")

    # Step 2: Import that HTML folder and compile it back into one ordered PDF
    items = HtmlFolderScanner.scan_paths([html_dir], sort_mode=HtmlSortMode.NATURAL)
    assert [it.filename for it in items] == ["page_1.html", "page_2.html"]

    rebuilt_pdf = tmp_path / "rebuilt_from_html.pdf"
    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    pdf_res = strategy.compile_to_pdf(
        items,
        HtmlToPdfOptions(strategy_key="pymupdf_story", include_cover_page=False),
        rebuilt_pdf,
    )
    assert pdf_res.total_pages >= 2
    with pymupdf.open(str(rebuilt_pdf)) as doc:
        full_text = "\n".join(p.get_text("text") for p in doc)
        assert "Design Patterns Overview" in full_text
        assert "Performance Engineering" in full_text
        assert full_text.index("Design Patterns Overview") < full_text.index(
            "Performance Engineering"
        )

    container.worker_manager.shutdown(wait=True)


# ── Case 12: Batch stress & performance test (25 ordered HTML chapters) ───────


def test_case_12_batch_25_html_files_order_and_speed(tmp_path: Path) -> None:
    folder = tmp_path / "batch_25"
    folder.mkdir()
    for i in range(1, 26):
        (folder / f"lesson_{i}.html").write_text(
            f"<!DOCTYPE html><html><head><title>Lesson {i:02d}</title></head>"
            f"<body><h1>Lesson {i} Title</h1>"
            f"<p>Structured body content for lesson number {i}.</p></body></html>",
            encoding="utf-8",
        )

    items = HtmlFolderScanner.scan_paths([folder], sort_mode=HtmlSortMode.NATURAL)
    assert len(items) == 25
    assert items[0].filename == "lesson_1.html"
    assert items[9].filename == "lesson_10.html"
    assert items[24].filename == "lesson_25.html"

    container = create_container()
    out_pdf = tmp_path / "batch_25.pdf"
    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    res = strategy.compile_to_pdf(
        items,
        HtmlToPdfOptions(
            strategy_key="pymupdf_story",
            include_cover_page=False,
            add_bookmarks=True,
            add_page_numbers=True,
        ),
        out_pdf,
    )

    assert res.total_pages == 25
    assert res.duration_ms < 10_000  # Should finish very fast in C
    with pymupdf.open(str(out_pdf)) as doc:
        assert "Lesson 1 Title" in doc[0].get_text("text")
        assert "Lesson 10 Title" in doc[9].get_text("text")
        assert "Lesson 25 Title" in doc[24].get_text("text")
        assert len(doc.get_toc()) == 25
        assert doc.get_toc()[9] == [1, "Lesson 10", 10]
        assert doc.get_toc()[24] == [1, "Lesson 25", 25]

    container.worker_manager.shutdown(wait=True)
