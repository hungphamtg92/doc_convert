"""PyMuPDF (fitz) Adapter / Facade with thread-safe LRU page rendering cache."""

from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
import threading

import pymupdf

from pdf2html.domain.interfaces import IPdfReader
from pdf2html.domain.models import DocumentMetadata


class PyMuPdfReader(IPdfReader):
    """High-speed C-backed PDF reader with bounded LRU cache for page previews."""

    def __init__(self, max_cached_pages: int = 48) -> None:
        self._max_cached_pages = max_cached_pages
        self._cache_lock = threading.RLock()
        self._page_cache: OrderedDict[tuple[str, float, int, float], bytes] = OrderedDict()

    def get_metadata(self, pdf_path: Path) -> DocumentMetadata:
        stat = pdf_path.stat()
        with pymupdf.open(str(pdf_path)) as doc:
            raw_meta = doc.metadata or {}
            return DocumentMetadata(
                title=(raw_meta.get("title") or "").strip(),
                author=(raw_meta.get("author") or "").strip(),
                subject=(raw_meta.get("subject") or "").strip(),
                page_count=len(doc),
                file_size_bytes=stat.st_size,
                is_encrypted=bool(doc.is_encrypted),
            )

    def render_page_png(
        self, pdf_path: Path, page_index: int, zoom: float = 1.5
    ) -> bytes:
        mtime = pdf_path.stat().st_mtime
        cache_key = (str(pdf_path.resolve()), mtime, page_index, round(zoom, 2))
        with self._cache_lock:
            cached = self._page_cache.get(cache_key)
            if cached is not None:
                self._page_cache.move_to_end(cache_key)
                return cached

        with pymupdf.open(str(pdf_path)) as doc:
            if page_index < 0 or page_index >= len(doc):
                raise IndexError(
                    f"Page index {page_index} out of range (0..{len(doc) - 1})."
                )
            page = doc[page_index]
            matrix = pymupdf.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            png_bytes = pix.tobytes("png")

        with self._cache_lock:
            self._page_cache[cache_key] = png_bytes
            self._page_cache.move_to_end(cache_key)
            while len(self._page_cache) > self._max_cached_pages:
                self._page_cache.popitem(last=False)

        return png_bytes

    @contextmanager
    def open_document(self, pdf_path: Path):
        doc = pymupdf.open(str(pdf_path))
        try:
            yield doc
        finally:
            doc.close()

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._page_cache.clear()
