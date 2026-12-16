# Pdf2Html Studio

A high-performance, cleanly architected, infinitely extensible bidirectional desktop GUI tool for:
1. **PDF → HTML**: Importing PDF files and outputting responsive or pixel-faithful HTML5 files with live preview & inspector.
2. **HTML Folder → Single Ordered PDF**: Importing a folder of HTML files, centralizing & ordering them (Natural sort, Name, Modified time, or Drag & Drop manual order), and compiling them into one unified PDF with bookmarks, cover page, page numbers, and live output PDF preview.

Built with **Python 3.13 + PySide6 (Qt 6 + Chromium QtWebEngine) + PyMuPDF**.

---

## Quick Start

```powershell
# Run using the project virtual environment
.\.venv\Scripts\python.exe main.py

# Or double-click run.bat
.\run.bat

# Pass PDFs or an HTML folder directly on startup
.\.venv\Scripts\python.exe main.py "C:\path\to\html_folder"
```

Run the automated test suite:

```powershell
.\.venv\Scripts\pytest.exe -v
```

---

## Design Pattern Compliance & Clean Architecture

Every layer enforces **SOLID** principles and strict dependency inversion (`domain` has zero UI or third-party imports):

| Pattern | Location | Purpose |
| :--- | :--- | :--- |
| **Clean / Hexagonal Architecture** | `src/pdf2html/{domain,application,infrastructure,presentation}` | Decouples core contracts from PyMuPDF and PySide6. |
| **Strategy Pattern (PDF→HTML)** | `IConversionStrategy` (`semantic_html`, `exact_layout`, `raw_text`) | Switch PDF-to-HTML algorithms per job or plug in new ones at runtime. |
| **Strategy Pattern (HTML→PDF)** | `IHtmlToPdfStrategy` (`chromium_print`, `pymupdf_story`) | Switch between Chromium CSS3/HTML5 printing and ultra-fast pure-C MuPDF Story compilation. |
| **Chain of Responsibility / Pipes & Filters** | `ConversionPipeline` + `IPostProcessor` | Enable, disable, reorder, or add custom HTML transformation stages dynamically. |
| **Microkernel / Plugin Pattern** | `PluginManager` + `IPlugin` + `./plugins/` | Drop any `.py` plugin file into `plugins/` to add PDF→HTML strategies, HTML→PDF engines, processors, or exporters without editing core code. |
| **Registry + Factory** | `ComponentRegistry[T]` + `EngineRegistry` | Thread-safe runtime lookup for all pluggable components. |
| **Observer / Event Bus** | `EventBus` + typed `DomainEvent`s | Decouples background worker threads from the GUI. |
| **Command Pattern** | `ConvertJobCommand`, `ConvertAllCommand`, `BuildOrderedPdfCommand`, `CancelHtmlToPdfCommand`, `ExportResultCommand` | Encapsulates user actions cleanly. |
| **Builder Pattern** | `HtmlDocumentBuilder`, `HtmlCentralizer` | Clean HTML5 assembly and centralized HTML folder bundling. |
| **Adapter / Facade** | `PyMuPdfReader` (`IPdfReader`) | Isolates PyMuPDF behind a clean interface with an LRU page-render cache. |
| **MVVM + Composition Root** | `MainViewModel`, `HtmlToPdfViewModel`, `MainWindow`, `bootstrap.py` | Keeps Qt widgets free of business logic while marshaling thread-safe Qt signals. |

---

## HTML Folder → Single Ordered PDF Highlights

- **Import Folder or Drag & Drop**: Recursive subfolder scan (or top-level only) collecting `.html` / `.htm` files and extracting each file's `<title>`.
- **Orderly Centralization**:
  - **Natural Order** (`chapter1.html`, `chapter2.html`, `chapter10.html`), **Filename A→Z / Z→A**, **Oldest / Newest Modified**, or **Manual Order** via drag-and-drop rows and **Top / Up / Down / End** buttons.
  - Check/uncheck individual files to include or exclude them from the compiled PDF.
- **Unified PDF Output**:
  - **Page Setup**: A4, Letter, Legal, A3; Portrait or Landscape; custom margins (mm).
  - **Structure**: Optional page breaks between HTML files, clickable **PDF Bookmarks (TOC Outline)** per HTML file, optional **Cover Page with Document Index**, crisp **Page Numbers (`Page X / Y`)**, and optional `.centralized.html` bundle export.
  - **3-Tab Live Workspace**: Preview each selected HTML file, preview the centralized ordered sequence, and inspect the compiled PDF page-by-page with bookmark jump!
