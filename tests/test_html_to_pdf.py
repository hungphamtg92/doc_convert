"""Tests for HTML Folder import, natural ordering, centralization, and single ordered PDF build."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from pdf2html.application.html_centralizer import HtmlCentralizer
from pdf2html.application.html_ordering import HtmlFolderScanner, sort_html_items
from pdf2html.bootstrap import create_container
from pdf2html.domain.interfaces import CancellationToken, ConversionCancelledError
from pdf2html.domain.models import (
    HtmlSortMode,
    HtmlToPdfOptions,
    PageOrientation,
    PageSizePreset,
)


def test_html_folder_scanner_natural_order_and_recursive_flag(
    sample_html_folder: Path,
) -> None:
    items = HtmlFolderScanner.scan_paths(
        [sample_html_folder],
        recursive=True,
        sort_mode=HtmlSortMode.NATURAL,
    )
    names = [it.filename for it in items]
    assert names == ["chapter1.html", "chapter2.html", "chapter10.html", "appendix1.htm"]
    assert items[0].title == "Chapter 1: Introduction"
    assert items[2].title == "Chapter 10: Conclusion"

    top_only = HtmlFolderScanner.scan_paths(
        [sample_html_folder],
        recursive=False,
        sort_mode=HtmlSortMode.NATURAL,
    )
    assert [it.filename for it in top_only] == [
        "chapter1.html",
        "chapter2.html",
        "chapter10.html",
    ]

    desc = sort_html_items(top_only, HtmlSortMode.NAME_DESC)
    assert [it.filename for it in desc] == [
        "chapter2.html",
        "chapter10.html",
        "chapter1.html",
    ]


def test_html_centralizer_rewrites_relative_assets_and_preserves_order(
    sample_html_folder: Path,
) -> None:
    items = HtmlFolderScanner.scan_paths(
        [sample_html_folder],
        recursive=True,
        sort_mode=HtmlSortMode.NATURAL,
    )
    opts = HtmlToPdfOptions(
        document_title="My Complete Book",
        include_cover_page=True,
        page_break_between_files=True,
    )
    centralized = HtmlCentralizer.build_centralized_html(items, opts, for_preview=True)

    assert "My Complete Book" in centralized
    assert "file://" in centralized
    assert centralized.index("Chapter 1 Intro") < centralized.index("Chapter 2 Architecture")
    assert centralized.index("Chapter 2 Architecture") < centralized.index("Chapter 10 Final Summary")
    assert centralized.index("Chapter 10 Final Summary") < centralized.index("Appendix Details")


def test_pymupdf_story_compiles_ordered_pdf_with_cover_bookmarks_and_page_numbers(
    sample_html_folder: Path, tmp_path: Path
) -> None:
    container = create_container()
    items = HtmlFolderScanner.scan_paths(
        [sample_html_folder],
        recursive=True,
        sort_mode=HtmlSortMode.NATURAL,
    )
    out_pdf = tmp_path / "ordered_book.pdf"
    options = HtmlToPdfOptions(
        strategy_key="pymupdf_story",
        document_title="Ordered Engineering Book",
        page_size=PageSizePreset.A4,
        orientation=PageOrientation.PORTRAIT,
        margin_mm=14.0,
        page_break_between_files=True,
        include_cover_page=True,
        add_bookmarks=True,
        add_page_numbers=True,
        save_centralized_html=True,
    )

    strategy = container.registry.html_to_pdf_strategies.get("pymupdf_story")
    result = strategy.compile_to_pdf(items, options, out_pdf)

    assert result.output_pdf_path == out_pdf.resolve()
    assert out_pdf.exists()
    assert result.source_files_count == 4
    assert result.total_pages == 5
    assert result.centralized_html_path is not None
    assert result.centralized_html_path.exists()

    with pymupdf.open(str(out_pdf)) as doc:
        assert len(doc) == 5
        assert doc.metadata.get("title") == "Ordered Engineering Book"

        assert "Ordered Engineering Book" in doc[0].get_text("text")
        assert "Chapter 1 Intro" in doc[1].get_text("text")
        assert "Chapter 2 Architecture" in doc[2].get_text("text")
        assert "Chapter 10 Final Summary" in doc[3].get_text("text")
        assert "Appendix Details" in doc[4].get_text("text")

        assert "Page 1 / 5" in doc[0].get_text("text")
        assert "Page 5 / 5" in doc[4].get_text("text")

        toc = doc.get_toc()
        assert len(toc) == 5
        assert toc[1][1] == "Chapter 1: Introduction"
        assert toc[1][2] == 2
        assert toc[3][1] == "Chapter 10: Conclusion"
        assert toc[3][2] == 4

    container.worker_manager.shutdown(wait=True)


def test_continuous_flow_mode_and_cancellation(
    sample_html_folder: Path, tmp_path: Path
) -> None:
    container = create_container()
    items = HtmlFolderScanner.scan_paths(
        [sample_html_folder], recursive=False, sort_mode=HtmlSortMode.NATURAL
    )

    out_pdf = tmp_path / "continuous.pdf"
    options = HtmlToPdfOptions(
        strategy_key="chromium_print",
        page_break_between_files=False,
        include_cover_page=False,
        add_page_numbers=False,
    )
    strategy = container.registry.html_to_pdf_strategies.get("chromium_print")
    result = strategy.compile_to_pdf(items, options, out_pdf)
    assert out_pdf.exists()
    assert result.total_pages >= 1
    with pymupdf.open(str(out_pdf)) as doc:
        full_text = "\n".join(page.get_text("text") for page in doc)
        assert full_text.index("Chapter 1 Intro") < full_text.index("Chapter 2 Architecture")
        assert full_text.index("Chapter 2 Architecture") < full_text.index("Chapter 10 Final Summary")

    token = CancellationToken()
    token.cancel()
    with pytest.raises(ConversionCancelledError):
        strategy.compile_to_pdf(items, options, tmp_path / "aborted.pdf", cancel_token=token)

    container.worker_manager.shutdown(wait=True)
