"""Entry point for Pdf2Html Studio bidirectional desktop GUI application."""

from __future__ import annotations

import logging
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from pdf2html import __app_name__
from pdf2html.bootstrap import create_container
from pdf2html.presentation.theme import STUDIO_QSS
from pdf2html.presentation.viewmodels.html_to_pdf_viewmodel import HtmlToPdfViewModel
from pdf2html.presentation.viewmodels.main_viewmodel import MainViewModel
from pdf2html.presentation.widgets.main_window import MainWindow


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setStyleSheet(STUDIO_QSS)

    plugins_dir = ROOT_DIR / "plugins"
    plugins_dir.mkdir(exist_ok=True)

    container = create_container(plugin_dirs=[plugins_dir])
    viewmodel = MainViewModel(
        registry=container.registry,
        event_bus=container.event_bus,
        worker_manager=container.worker_manager,
        plugin_manager=container.plugin_manager,
    )
    html_to_pdf_vm = HtmlToPdfViewModel(
        registry=container.registry,
        event_bus=container.event_bus,
        worker_manager=container.worker_manager,
    )

    window = MainWindow(viewmodel, html_to_pdf_vm)
    window.show()

    cli_paths = [Path(arg) for arg in sys.argv[1:] if Path(arg).exists()]
    if cli_paths:
        has_html = any(
            p.suffix.lower() in (".html", ".htm")
            or (p.is_dir() and any(p.rglob("*.htm*")))
            for p in cli_paths
        )
        has_pdf = any(
            p.suffix.lower() == ".pdf" or (p.is_dir() and any(p.rglob("*.pdf")))
            for p in cli_paths
        )
        if has_html and not has_pdf:
            window.switch_mode(1)
            html_to_pdf_vm.import_paths(cli_paths)
        else:
            viewmodel.add_paths(cli_paths)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
