"""Integration tests for Strategies, Post-Processors, Exporters, and LRU PDF Reader."""

from __future__ import annotations

from pathlib import Path

from pdf2html.bootstrap import create_container
from pdf2html.domain.models import ConversionOptions


def test_semantic_strategy_with_toc_embedded_images_and_theme(sample_pdf: Path) -> None:
    container = create_container()
    options = ConversionOptions(
        strategy_key="semantic_html",
        enabled_processors=["toc_generator", "image_optimizer", "theme_injector"],
        theme="midnight_dark",
        embed_images=True,
        extract_images=True,
        generate_toc=True,
    )
    result = container.pipeline.execute("sem-1", sample_pdf, options)

    assert "<h1>Design Patterns Overview</h1>" in result.html_content or "Design Patterns Overview" in result.html_content
    assert 'class="toc-nav"' in result.html_content
    assert "data:image/png;base64," in result.html_content
    assert 'loading="lazy"' in result.html_content
    assert 'data-theme="midnight_dark"' in result.html_content
    assert result.stats.page_count == 2
    assert result.stats.image_count >= 1
    assert result.stats.word_count > 10
    assert result.stats.duration_ms > 0
    container.worker_manager.shutdown(wait=True)


def test_external_assets_export_creates_assets_folder(
    sample_pdf: Path, tmp_path: Path
) -> None:
    container = create_container()
    options = ConversionOptions(
        strategy_key="semantic_html",
        enabled_processors=["image_optimizer", "theme_injector"],
        embed_images=False,
        extract_images=True,
    )
    result = container.pipeline.execute("sem-ext", sample_pdf, options)
    assert "architecture_guide_assets/" in result.html_content

    exporter = container.registry.exporters.get("filesystem")
    out_html = exporter.export(result, tmp_path / "architecture_guide.html")
    assets_dir = tmp_path / "architecture_guide_assets"

    assert out_html.exists()
    assert assets_dir.is_dir()
    assert len(list(assets_dir.iterdir())) >= 1
    container.worker_manager.shutdown(wait=True)


def test_exact_layout_and_raw_text_strategies_and_minifier(sample_pdf: Path) -> None:
    container = create_container()

    exact = container.pipeline.execute(
        "exact-1",
        sample_pdf,
        ConversionOptions(
            strategy_key="exact_layout",
            enabled_processors=["theme_injector"],
        ),
    )
    assert "exact-page-sheet" in exact.html_content
    assert "Design Patterns Overview" in exact.html_content
    assert exact.stats.page_count == 2

    raw = container.pipeline.execute(
        "raw-1",
        sample_pdf,
        ConversionOptions(
            strategy_key="raw_text",
            enabled_processors=["theme_injector"],
            minify_html=True,
        ),
    )
    assert "Design Patterns Overview" in raw.html_content
    assert "<!--" not in raw.html_content
    assert "><" in raw.html_content
    container.worker_manager.shutdown(wait=True)


def test_pdf_reader_metadata_and_lru_page_cache(sample_pdf: Path) -> None:
    container = create_container()
    meta = container.reader.get_metadata(sample_pdf)
    assert meta.title == "Architecture Guide"
    assert meta.author == "Test Author"
    assert meta.page_count == 2
    assert meta.file_size_bytes > 0

    png_first = container.reader.render_page_png(sample_pdf, 0, zoom=1.2)
    png_cached = container.reader.render_page_png(sample_pdf, 0, zoom=1.2)
    assert png_first.startswith(b"\x89PNG")
    assert png_first is png_cached  # Served directly from LRU cache
    container.worker_manager.shutdown(wait=True)
