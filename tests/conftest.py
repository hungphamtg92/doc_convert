"""Pytest fixtures creating real synthetic PDFs and an ordered HTML folder."""

from __future__ import annotations

from pathlib import Path
import struct
import sys
import zlib

import pytest
import pymupdf

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def _make_tiny_png(width: int = 8, height: int = 8) -> bytes:
    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

    raw_rows = b"".join(b"\x00" + (b"\x25\x63\xeb" * width) for _ in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw_rows))
        + chunk(b"IEND", b"")
    )


@pytest.fixture()
def sample_pdf(tmp_path: Path) -> Path:
    pdf_path = tmp_path / "architecture_guide.pdf"
    doc = pymupdf.open()
    doc.set_metadata(
        {
            "title": "Architecture Guide",
            "author": "Test Author",
            "subject": "Design Patterns",
        }
    )

    page1 = doc.new_page(width=595, height=842)
    page1.insert_text((50, 70), "Design Patterns Overview", fontsize=22)
    page1.insert_text(
        (50, 115),
        "Clean architecture separates business rules from UI frameworks and PDF engines.",
        fontsize=11,
    )
    page1.insert_text((50, 155), "Core Benefits", fontsize=16)
    page1.insert_text((60, 185), "- Unlimited plugin extensibility via microkernel", fontsize=11)
    page1.insert_text((60, 205), "- Smooth 60fps UI via background worker pools", fontsize=11)
    page1.insert_image(pymupdf.Rect(50, 230, 150, 330), stream=_make_tiny_png())

    page2 = doc.new_page(width=595, height=842)
    page2.insert_text((50, 70), "Performance Engineering", fontsize=16)
    page2.insert_text(
        (50, 110),
        "Cooperative cancellation tokens and LRU page caches keep latency low.",
        fontsize=11,
    )

    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


@pytest.fixture()
def sample_html_folder(tmp_path: Path) -> Path:
    root = tmp_path / "book_html"
    root.mkdir()
    (root / "logo.png").write_bytes(_make_tiny_png(12, 12))

    (root / "chapter10.html").write_text(
        "<!DOCTYPE html><html><head><title>Chapter 10: Conclusion</title></head>"
        "<body><h1>Chapter 10 Final Summary</h1><p>Tenth chapter body text.</p></body></html>",
        encoding="utf-8",
    )
    (root / "chapter1.html").write_text(
        "<!DOCTYPE html><html><head><title>Chapter 1: Introduction</title></head>"
        "<body><h1>Chapter 1 Intro</h1><p>First chapter content.</p>"
        '<img src="logo.png" alt="Logo"></body></html>',
        encoding="utf-8",
    )
    (root / "chapter2.html").write_text(
        "<!DOCTYPE html><html><head><title>Chapter 2: Architecture</title></head>"
        "<body><h1>Chapter 2 Architecture</h1><p>Second chapter content.</p></body></html>",
        encoding="utf-8",
    )

    sub = root / "z_appendix"
    sub.mkdir()
    (sub / "appendix1.htm").write_text(
        "<!DOCTYPE html><html><head><title>Appendix A</title></head>"
        "<body><h1>Appendix Details</h1><p>Subfolder appendix content.</p></body></html>",
        encoding="utf-8",
    )
    return root
