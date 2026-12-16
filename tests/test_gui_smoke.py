"""Offscreen PySide6 GUI & MVVM ViewModel smoke tests for both PDF->HTML and HTML->PDF."""

from __future__ import annotations

import os
from pathlib import Path
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from PySide6.QtWidgets import QApplication

from pdf2html.bootstrap import create_container
from pdf2html.domain.models import HtmlToPdfResult, JobStatus
from pdf2html.presentation.viewmodels.html_to_pdf_viewmodel import HtmlToPdfViewModel
from pdf2html.presentation.viewmodels.main_viewmodel import MainViewModel
from pdf2html.presentation.widgets.main_window import MainWindow


def test_mainwindow_pdf_to_html_and_html_folder_to_ordered_pdf(
    sample_pdf: Path, sample_html_folder: Path, tmp_path: Path
) -> None:
    app = QApplication.instance() or QApplication([])
    plugins_dir = Path(__file__).resolve().parent.parent / "plugins"

    container = create_container(plugin_dirs=[plugins_dir], max_workers=2)
    vm = MainViewModel(
        registry=container.registry,
        event_bus=container.event_bus,
        worker_manager=container.worker_manager,
        plugin_manager=container.plugin_manager,
    )
    h2p_vm = HtmlToPdfViewModel(
        registry=container.registry,
        event_bus=container.event_bus,
        worker_manager=container.worker_manager,
    )
    window = MainWindow(vm, h2p_vm)

    # 1. Mode 0: PDF -> HTML
    added = vm.add_paths([sample_pdf])
    assert len(added) == 1
    job = added[0]

    deadline = time.monotonic() + 10.0
    while job.status != JobStatus.COMPLETED and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)

    assert job.status == JobStatus.COMPLETED
    assert job.result is not None
    assert "Design Patterns Overview" in job.result.html_content
    assert "Reading Time & Export Footer (Plugin)" in job.result.stats.processors_applied

    exported = vm.export_selected(tmp_path / "gui_exported.html")
    assert exported is not None and exported.exists()

    # 2. Mode 1: HTML Folder -> Single Ordered PDF
    window.switch_mode(1)
    imported_htmls = h2p_vm.import_paths([sample_html_folder])
    assert [it.filename for it in imported_htmls] == [
        "chapter1.html",
        "chapter2.html",
        "chapter10.html",
        "appendix1.htm",
    ]

    ch10_id = imported_htmls[2].item_id
    h2p_vm.move_item_to_edge(ch10_id, to_top=True)
    assert h2p_vm.items[0].filename == "chapter10.html"

    completed_results: list[HtmlToPdfResult] = []
    h2p_vm.build_completed.connect(completed_results.append)

    out_pdf = tmp_path / "custom_ordered.pdf"
    h2p_vm.update_options(
        strategy_key="pymupdf_story",
        include_cover_page=False,
        page_break_between_files=True,
    )
    h2p_vm.build_pdf(out_pdf)

    deadline = time.monotonic() + 10.0
    while not completed_results and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)

    assert len(completed_results) == 1
    res = completed_results[0]
    assert res.output_pdf_path == out_pdf.resolve()
    assert res.total_pages == 4

    with pymupdf.open(str(out_pdf)) as doc:
        assert "Chapter 10 Final Summary" in doc[0].get_text("text")
        assert "Chapter 1 Intro" in doc[1].get_text("text")

    rendered_pages: list[bytes] = []
    h2p_vm.pdf_page_rendered.connect(
        lambda _idx, png, _err: rendered_pages.append(png)
    )
    h2p_vm.request_output_pdf_page(0, zoom=1.0)
    deadline = time.monotonic() + 5.0
    while not rendered_pages and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)

    assert rendered_pages and rendered_pages[0].startswith(b"\x89PNG")

    window.close()
    app.processEvents()
