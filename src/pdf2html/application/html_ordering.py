"""HTML folder scanner and natural/metadata ordering strategies."""

from __future__ import annotations

import html
from pathlib import Path
import re

from pdf2html.domain.models import HtmlSortMode, HtmlSourceItem

_HTML_EXTENSIONS = {".html", ".htm"}
_NUM_SPLIT_RE = re.compile(r"(\d+)")
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def natural_sort_key(text: str) -> list[tuple[int, int | str]]:
    """Return a natural human-friendly sort key (e.g. ch1 < ch2 < ch10)."""
    parts: list[tuple[int, int | str]] = []
    for chunk in _NUM_SPLIT_RE.split(text.lower()):
        if not chunk:
            continue
        if chunk.isdigit():
            parts.append((0, int(chunk)))
        else:
            parts.append((1, chunk))
    return parts


def sort_html_items(
    items: list[HtmlSourceItem], mode: HtmlSortMode
) -> list[HtmlSourceItem]:
    """Order HtmlSourceItem objects according to the selected HtmlSortMode."""
    if mode == HtmlSortMode.MANUAL:
        return list(items)
    if mode == HtmlSortMode.NATURAL:
        return sorted(
            items,
            key=lambda it: natural_sort_key(it.relative_path or it.filename),
        )
    if mode == HtmlSortMode.NAME_ASC:
        return sorted(
            items,
            key=lambda it: (it.relative_path or it.filename).lower(),
        )
    if mode == HtmlSortMode.NAME_DESC:
        return sorted(
            items,
            key=lambda it: (it.relative_path or it.filename).lower(),
            reverse=True,
        )
    if mode == HtmlSortMode.MODIFIED_ASC:
        return sorted(items, key=lambda it: (it.modified_ts, it.filename.lower()))
    if mode == HtmlSortMode.MODIFIED_DESC:
        return sorted(
            items,
            key=lambda it: (it.modified_ts, it.filename.lower()),
            reverse=True,
        )
    return list(items)


class HtmlFolderScanner:
    """Scans folders and file lists to collect HtmlSourceItems cleanly."""

    @staticmethod
    def extract_html_title(file_path: Path) -> str:
        """Read only the first 16 KB of an HTML file to extract its <title> quickly."""
        try:
            with file_path.open("rb") as fh:
                head_bytes = fh.read(16_384)
            head_text = head_bytes.decode("utf-8", errors="ignore")
            match = _TITLE_RE.search(head_text)
            if match:
                cleaned = " ".join(html.unescape(match.group(1)).split()).strip()
                if cleaned:
                    return cleaned
        except OSError:
            pass
        return ""

    @classmethod
    def scan_paths(
        cls,
        paths: list[Path],
        *,
        recursive: bool = True,
        sort_mode: HtmlSortMode = HtmlSortMode.NATURAL,
        existing_paths: set[Path] | None = None,
    ) -> list[HtmlSourceItem]:
        """Collect all .html/.htm files from given folders or file paths."""
        seen: set[Path] = set(existing_paths or ())
        collected: list[HtmlSourceItem] = []

        for raw in paths:
            resolved = raw.resolve()
            if resolved.is_dir():
                iterator = resolved.rglob("*") if recursive else resolved.iterdir()
                for candidate in iterator:
                    if not candidate.is_file():
                        continue
                    if candidate.suffix.lower() not in _HTML_EXTENSIONS:
                        continue
                    if any(part.startswith(".") for part in candidate.relative_to(resolved).parts):
                        continue
                    cand_resolved = candidate.resolve()
                    if cand_resolved in seen:
                        continue
                    seen.add(cand_resolved)
                    rel = candidate.relative_to(resolved).as_posix()
                    collected.append(cls._build_item(cand_resolved, rel))
            elif resolved.is_file() and resolved.suffix.lower() in _HTML_EXTENSIONS:
                if resolved not in seen:
                    seen.add(resolved)
                    collected.append(cls._build_item(resolved, resolved.name))

        return sort_html_items(collected, sort_mode)

    @classmethod
    def _build_item(cls, file_path: Path, relative_path: str) -> HtmlSourceItem:
        try:
            st = file_path.stat()
            size = st.st_size
            mtime = st.st_mtime
        except OSError:
            size = 0
            mtime = 0.0

        return HtmlSourceItem(
            source_path=file_path,
            relative_path=relative_path,
            title=cls.extract_html_title(file_path),
            file_size_bytes=size,
            modified_ts=mtime,
            included=True,
        )
