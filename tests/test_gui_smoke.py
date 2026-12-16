"""Offscreen PySide6 GUI & MVVM ViewModel smoke tests."""

from __future__ import annotations

import os
from pathlib import Path
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from pdf2html.bootstrap import create_container
from pdf2html.domain.models import JobStatus
from pdf2html.presentation.viewmodels.main_viewmodel import MainViewModel
from pdf2html.presentation.widgets.main_window import MainWindow


def test_mainwindow_import_async_convert_and_export(
    sample_pdf: Path, tmp_path: Path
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
    window = MainWindow(vm)

    # Import PDF through ViewModel (auto-selects & triggers async conversion)
    added = vm.add_paths([sample_pdf])
    assert len(added) == 1
    job = added[0]

    # Pump Qt event loop until background conversion finishes (fast, < 5s timeout)
    deadline = time.monotonic() + 10.0
    while job.status != JobStatus.COMPLETED and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)

    assert job.status == JobStatus.COMPLETED
    assert job.result is not None
    assert "Design Patterns Overview" in job.result.html_content
    assert "Reading Time & Export Footer (Plugin)" in job.result.stats.processors_applied

    # Test export through ViewModel
    exported = vm.export_selected(tmp_path / "gui_exported.html")
    assert exported is not None
    assert exported.exists()

    # Test async PDF page preview rendering for Split PDF vs HTML mode
    rendered_pages: list[bytes] = []
    vm.pdf_page_rendered.connect(
        lambda _jid, _idx, png, _err: rendered_pages.append(png)
    )
    vm.request_pdf_page_preview(job.job_id, 0, zoom=1.0)
    deadline = time.monotonic() + 5.0
    while not rendered_pages and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)

    assert rendered_pages and rendered_pages[0].startswith(b"\x89PNG")

    window.close()
    app.processEvents()
