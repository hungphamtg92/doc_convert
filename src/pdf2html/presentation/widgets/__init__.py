"""Presentation widgets package."""

from .drop_zone import PdfQueuePanel
from .main_window import MainWindow
from .pipeline_panel import PipelineConfigPanel
from .plugin_dialog import PluginManagerDialog
from .preview_panel import LivePreviewPanel

__all__ = [
    "LivePreviewPanel",
    "MainWindow",
    "PdfQueuePanel",
    "PipelineConfigPanel",
    "PluginManagerDialog",
]
