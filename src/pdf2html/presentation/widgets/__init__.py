"""Presentation widgets package."""

from .drop_zone import PdfQueuePanel
from .html_to_pdf_workspace import HtmlToPdfWorkspace
from .main_window import MainWindow
from .pipeline_panel import PipelineConfigPanel
from .plugin_dialog import PluginManagerDialog
from .preview_panel import HtmlRenderSurface, LivePreviewPanel

__all__ = [
    "HtmlRenderSurface",
    "HtmlToPdfWorkspace",
    "LivePreviewPanel",
    "MainWindow",
    "PdfQueuePanel",
    "PipelineConfigPanel",
    "PluginManagerDialog",
]
