"""Filesystem Exporter writing standalone HTML or HTML + external assets folder."""

from __future__ import annotations

from pathlib import Path

from pdf2html.domain.interfaces import IExporter
from pdf2html.domain.models import ConversionResult


class FilesystemExporter(IExporter):
    """Exports HTML to disk atomically, alongside external assets when linked."""

    @property
    def key(self) -> str:
        return "filesystem"

    @property
    def name(self) -> str:
        return "Local Filesystem (HTML + Optional Assets)"

    def export(self, result: ConversionResult, output_path: Path) -> Path:
        target = output_path.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)

        # Write external assets only if referenced in the HTML (i.e. embed_images=False)
        assets_dir_name = f"{result.source_path.stem}_assets"
        if result.assets and assets_dir_name in result.html_content:
            assets_dir = target.parent / assets_dir_name
            assets_dir.mkdir(parents=True, exist_ok=True)
            for asset in result.assets:
                asset_file = assets_dir / asset.filename
                asset_file.write_bytes(asset.data)

        # Atomic-style temp write to avoid partial/corrupted HTML files
        tmp_path = target.with_suffix(target.suffix + ".tmp")
        tmp_path.write_text(result.html_content, encoding="utf-8")
        tmp_path.replace(target)
        return target
