"""Built-in HTML-folder-to-single-ordered-PDF strategies."""

from .chromium_print_strategy import ChromiumHtmlToPdfStrategy
from .pymupdf_story_strategy import PyMuPdfStoryHtmlToPdfStrategy

__all__ = [
    "ChromiumHtmlToPdfStrategy",
    "PyMuPdfStoryHtmlToPdfStrategy",
]
