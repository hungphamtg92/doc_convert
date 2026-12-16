# Pdf2Html Studio

A high-performance, cleanly architected, infinitely extensible desktop GUI tool for importing **PDF** files and outputting responsive or pixel-faithful **HTML5** files.

Built with **Python 3.13 + PySide6 (Qt 6 + Chromium QtWebEngine) + PyMuPDF (C-backed MuPDF)**.

---

## Quick Start

```powershell
# Run using the project virtual environment
.\.venv\Scripts\python.exe main.py

# Or pass PDF files / folders directly on startup
.\.venv\Scripts\python.exe main.py "C:\path\to\document.pdf"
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
| **Strategy Pattern** | `IConversionStrategy` (`semantic_html`, `exact_layout`, `raw_text`) | Switch conversion engines per job or plug in new engines at runtime. |
| **Chain of Responsibility / Pipes & Filters** | `ConversionPipeline` + `IPostProcessor` | Enable, disable, reorder, or add custom HTML transformation stages dynamically. |
| **Microkernel / Plugin Pattern** | `PluginManager` + `IPlugin` + `./plugins/` | Drop any `.py` plugin file into `plugins/` and hot-reload without editing core code. |
| **Registry + Factory** | `ComponentRegistry[T]` + `EngineRegistry` | Thread-safe runtime lookup for strategies, processors, and exporters. |
| **Observer / Event Bus** | `EventBus` + typed `DomainEvent`s | Decouples background worker threads from the GUI. |
| **Command Pattern** | `ConvertJobCommand`, `ConvertAllCommand`, `CancelJobCommand`, `ExportResultCommand` | Encapsulates user actions cleanly. |
| **Builder Pattern** | `HtmlDocumentBuilder` | Clean, safe HTML5 document assembly. |
| **Adapter / Facade** | `PyMuPdfReader` (`IPdfReader`) | Isolates PyMuPDF behind a clean interface with an LRU page-render cache. |
| **MVVM** | `MainViewModel` + PySide6 Widgets | Keeps Qt widgets free of business logic while marshaling thread-safe Qt signals. |
| **Composition Root (DI)** | `src/pdf2html/bootstrap.py` | Single place wiring all dependencies cleanly. |

---

## Smooth & Fast GUI Performance

- **100% Non-Blocking UI Thread**: Metadata inspection, parallel PDF conversions, and PDF page preview rendering all execute off-thread in dedicated `ThreadPoolExecutor` pools.
- **Cooperative Cancellation**: `CancellationToken` is checked on every PDF page so canceling large jobs responds immediately.
- **Throttled Progress Events**: Progress updates are coalesced (~35 ms intervals) so batch conversions never saturate the Qt event loop.
- **Debounced Live Preview**: Tweaking themes, strategies, or pipeline stages debounces (160 ms) for silky-smooth real-time previewing.
- **LRU Page Render Cache**: Switching pages in **Split PDF vs. HTML** view caches rendered PNGs in memory for instant navigation.
- **Chromium Live Preview + Source Guard**: Uses `QWebEngineView` for full HTML5/CSS3 fidelity (with automatic `QTextBrowser` fallback) and safely truncates giant inline-Base64 source views with a one-click *Load Full Source* button.

---

## Unlimited Extensibility: Writing a Custom Plugin

Create a new `.py` file inside `./plugins/` (see `plugins/watermark_footer_plugin.py` for a full working example):

```python
from pdf2html.domain.interfaces import IPlugin, IPostProcessor, PluginContext
from pdf2html.domain.models import ConversionContext, ProcessorMetadata

class CustomProcessor(IPostProcessor):
    @property
    def metadata(self) -> ProcessorMetadata:
        return ProcessorMetadata(
            key="my_custom_stage",
            name="My Custom Stage",
            description="Transforms HTML output however you want.",
            default_order=60,
        )

    def process(self, context: ConversionContext, cancel_token=None) -> ConversionContext:
        context.body_html = f"<div class='custom-wrap'>{context.body_html}</div>"
        return context

class MyPlugin(IPlugin):
    plugin_id = "user.my_plugin"
    name = "My Custom Plugin"
    version = "1.0.0"

    def register(self, context: PluginContext) -> None:
        context.register_processor(CustomProcessor())
        # You can also call:
        # context.register_strategy(MyCustomStrategy())
        # context.register_exporter(MyCloudOrZipExporter())
```

Then click **Plugins → Hot-Reload All** inside the GUI — your new strategy, processor, or exporter appears immediately!
