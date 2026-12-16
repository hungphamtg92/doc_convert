"""Right Configuration Panel: Strategy selector, Pipeline chain editor, Theme & Export."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pdf2html.application.registry import EngineRegistry
from pdf2html.domain.models import ConversionOptions
from pdf2html.infrastructure.processors.theme_injector import THEMES


class PipelineConfigPanel(QFrame):
    """Configures Strategy, ordered Post-Processor Pipeline, Theme, and Export."""

    strategy_changed = Signal(str)
    theme_changed = Signal(str)
    processors_changed = Signal(list)  # list[str] ordered enabled keys
    option_toggled = Signal(str, object)
    auto_preview_toggled = Signal(bool)
    output_dir_changed = Signal(object)  # Path | None
    export_current_requested = Signal()
    convert_all_requested = Signal()

    def __init__(
        self,
        registry: EngineRegistry,
        options: ConversionOptions,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("panelCard")
        self._registry = registry
        self._options = options

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        # ── 1. Conversion Strategy (Strategy Pattern) ─────────────────────────
        strat_title = QLabel("CONVERSION STRATEGY")
        strat_title.setObjectName("sectionTitle")
        layout.addWidget(strat_title)

        self._strategy_combo = QComboBox()
        self._strategy_combo.currentIndexChanged.connect(self._on_strategy_index)
        layout.addWidget(self._strategy_combo)

        self._strategy_desc = QLabel("")
        self._strategy_desc.setObjectName("mutedLabel")
        self._strategy_desc.setWordWrap(True)
        layout.addWidget(self._strategy_desc)

        # ── 2. HTML Theme Preset ──────────────────────────────────────────────
        theme_title = QLabel("OUTPUT THEME")
        theme_title.setObjectName("sectionTitle")
        layout.addWidget(theme_title)

        self._theme_combo = QComboBox()
        for key, (label, _) in THEMES.items():
            self._theme_combo.addItem(label, key)
        self._theme_combo.currentIndexChanged.connect(self._on_theme_index)
        layout.addWidget(self._theme_combo)

        # ── 3. Post-Processor Pipeline (Chain of Responsibility) ──────────────
        pipe_header = QHBoxLayout()
        pipe_title = QLabel("PIPELINE STAGES")
        pipe_title.setObjectName("sectionTitle")
        pipe_header.addWidget(pipe_title)
        pipe_header.addStretch()

        self._up_btn = QPushButton("▲")
        self._up_btn.setFixedSize(26, 24)
        self._up_btn.setToolTip("Move selected stage earlier in pipeline")
        self._up_btn.clicked.connect(lambda: self._move_processor(-1))
        pipe_header.addWidget(self._up_btn)

        self._down_btn = QPushButton("▼")
        self._down_btn.setFixedSize(26, 24)
        self._down_btn.setToolTip("Move selected stage later in pipeline")
        self._down_btn.clicked.connect(lambda: self._move_processor(1))
        pipe_header.addWidget(self._down_btn)
        layout.addLayout(pipe_header)

        self._proc_list = QListWidget()
        self._proc_list.setMinimumHeight(135)
        self._proc_list.setMaximumHeight(185)
        self._proc_list.itemChanged.connect(self._emit_enabled_processors)
        layout.addWidget(self._proc_list)

        # ── 4. Conversion Flags ───────────────────────────────────────────────
        opt_title = QLabel("CONVERSION OPTIONS")
        opt_title.setObjectName("sectionTitle")
        layout.addWidget(opt_title)

        self._chk_embed = QCheckBox("Self-contained HTML (embed Base64 images)")
        self._chk_embed.setChecked(options.embed_images)
        self._chk_embed.toggled.connect(
            lambda v: self.option_toggled.emit("embed_images", v)
        )
        layout.addWidget(self._chk_embed)

        self._chk_images = QCheckBox("Extract embedded PDF images")
        self._chk_images.setChecked(options.extract_images)
        self._chk_images.toggled.connect(
            lambda v: self.option_toggled.emit("extract_images", v)
        )
        layout.addWidget(self._chk_images)

        self._chk_pages = QCheckBox("Show page markers")
        self._chk_pages.setChecked(options.include_page_numbers)
        self._chk_pages.toggled.connect(
            lambda v: self.option_toggled.emit("include_page_numbers", v)
        )
        layout.addWidget(self._chk_pages)

        self._chk_toc = QCheckBox("Auto-generate Table of Contents")
        self._chk_toc.setChecked(options.generate_toc)
        self._chk_toc.toggled.connect(
            lambda v: self.option_toggled.emit("generate_toc", v)
        )
        layout.addWidget(self._chk_toc)

        self._chk_minify = QCheckBox("Minify output HTML")
        self._chk_minify.setChecked(options.minify_html)
        self._chk_minify.toggled.connect(
            lambda v: self.option_toggled.emit("minify_html", v)
        )
        layout.addWidget(self._chk_minify)

        self._chk_auto = QCheckBox("Live auto-preview on option change")
        self._chk_auto.setChecked(True)
        self._chk_auto.toggled.connect(self.auto_preview_toggled.emit)
        layout.addWidget(self._chk_auto)

        # ── 5. Batch Output Directory & Export Actions ────────────────────────
        exp_title = QLabel("EXPORT DESTINATION")
        exp_title.setObjectName("sectionTitle")
        layout.addWidget(exp_title)

        dir_row = QHBoxLayout()
        self._out_dir_edit = QLineEdit()
        self._out_dir_edit.setPlaceholderText("Select batch output folder...")
        self._out_dir_edit.setReadOnly(True)
        dir_row.addWidget(self._out_dir_edit, 1)

        browse_btn = QPushButton("Browse")
        browse_btn.clicked.connect(self._browse_output_dir)
        dir_row.addWidget(browse_btn)
        layout.addLayout(dir_row)

        self._export_one_btn = QPushButton("Export Current HTML...")
        self._export_one_btn.setObjectName("primaryButton")
        self._export_one_btn.clicked.connect(self.export_current_requested.emit)
        layout.addWidget(self._export_one_btn)

        self._convert_all_btn = QPushButton("Convert & Export All Queue")
        self._convert_all_btn.clicked.connect(self.convert_all_requested.emit)
        layout.addWidget(self._convert_all_btn)

        layout.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)

        self.refresh_from_registry()

    def refresh_from_registry(self) -> None:
        """Repopulate strategies and processors (including newly loaded plugins)."""
        # Strategies
        current_key = self._strategy_combo.currentData() or self._options.strategy_key
        self._strategy_combo.blockSignals(True)
        self._strategy_combo.clear()
        selected_idx = 0
        for idx, strategy in enumerate(self._registry.strategies.all()):
            meta = strategy.metadata
            self._strategy_combo.addItem(meta.name, meta.key)
            if meta.key == current_key:
                selected_idx = idx
        self._strategy_combo.setCurrentIndex(selected_idx)
        self._strategy_combo.blockSignals(False)
        self._update_strategy_description()

        # Processors
        existing_checked = set(self._options.enabled_processors)
        self._proc_list.blockSignals(True)
        self._proc_list.clear()
        for proc in self._registry.ordered_processors():
            meta = proc.metadata
            item = QListWidgetItem(meta.name)
            item.setData(Qt.ItemDataRole.UserRole, meta.key)
            item.setToolTip(f"{meta.description}\nAuthor: {meta.author} (v{meta.version})")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            is_enabled = (
                meta.key in existing_checked
                if existing_checked
                else meta.default_enabled
            )
            item.setCheckState(
                Qt.CheckState.Checked if is_enabled else Qt.CheckState.Unchecked
            )
            self._proc_list.addItem(item)
        self._proc_list.blockSignals(False)

    def set_output_dir(self, directory: Path) -> None:
        self._out_dir_edit.setText(str(directory))
        self.output_dir_changed.emit(directory)

    def _on_strategy_index(self, _index: int) -> None:
        key = self._strategy_combo.currentData()
        self._update_strategy_description()
        if key:
            self.strategy_changed.emit(str(key))

    def _update_strategy_description(self) -> None:
        key = self._strategy_combo.currentData()
        if key and self._registry.strategies.has(str(key)):
            meta = self._registry.strategies.get(str(key)).metadata
            self._strategy_desc.setText(f"{meta.description} (v{meta.version})")
        else:
            self._strategy_desc.setText("")

    def _on_theme_index(self, _index: int) -> None:
        key = self._theme_combo.currentData()
        if key:
            self.theme_changed.emit(str(key))

    def _move_processor(self, delta: int) -> None:
        row = self._proc_list.currentRow()
        if row < 0:
            return
        target = row + delta
        if target < 0 or target >= self._proc_list.count():
            return
        self._proc_list.blockSignals(True)
        item = self._proc_list.takeItem(row)
        self._proc_list.insertItem(target, item)
        self._proc_list.setCurrentRow(target)
        self._proc_list.blockSignals(False)
        self._emit_enabled_processors()

    def _emit_enabled_processors(self, *_args) -> None:
        enabled: list[str] = []
        for idx in range(self._proc_list.count()):
            item = self._proc_list.item(idx)
            if item.checkState() == Qt.CheckState.Checked:
                enabled.append(str(item.data(Qt.ItemDataRole.UserRole)))
        self.processors_changed.emit(enabled)

    def _browse_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Select Batch HTML Output Directory"
        )
        if folder:
            self.set_output_dir(Path(folder))
