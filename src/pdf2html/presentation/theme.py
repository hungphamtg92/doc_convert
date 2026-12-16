"""Modern high-contrast dark studio stylesheet (QSS) for PySide6."""

STUDIO_QSS = """
QMainWindow, QDialog {
    background-color: #0f172a;
    color: #e2e8f0;
    font-family: "Segoe UI", "Inter", -apple-system, sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e2e8f0;
}

QToolBar {
    background-color: #111c33;
    border-bottom: 1px solid #1e293b;
    spacing: 8px;
    padding: 8px 12px;
}

QToolBar QToolButton {
    background-color: #1e293b;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 6px 12px;
    font-weight: 600;
}

QToolBar QToolButton:hover {
    background-color: #29384f;
    border-color: #60a5fa;
}

QToolBar QToolButton:pressed {
    background-color: #1d4ed8;
}

QStatusBar {
    background-color: #111c33;
    border-top: 1px solid #1e293b;
    color: #94a3b8;
    padding: 4px 10px;
}

QSplitter::handle {
    background-color: #1e293b;
    width: 2px;
    height: 2px;
}

QSplitter::handle:hover {
    background-color: #3b82f6;
}

QFrame#panelCard {
    background-color: #131f37;
    border: 1px solid #1e293b;
    border-radius: 10px;
}

QFrame#modeBar {
    background-color: #0c1425;
    border: 1px solid #1e293b;
    border-radius: 8px;
    padding: 2px;
}

QLabel#sectionTitle {
    font-size: 12px;
    font-weight: 700;
    color: #93c5fd;
    letter-spacing: 0.6px;
    text-transform: uppercase;
}

QLabel#mutedLabel {
    color: #94a3b8;
    font-size: 12px;
}

QLabel#metricPill {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 4px 10px;
    color: #e2e8f0;
    font-size: 12px;
    font-weight: 600;
}

QPushButton {
    background-color: #1e293b;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 7px 12px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #2a3a52;
    border-color: #60a5fa;
}

QPushButton:pressed {
    background-color: #1e3a8a;
}

QPushButton:disabled {
    background-color: #172033;
    color: #64748b;
    border-color: #1e293b;
}

QPushButton#primaryButton {
    background-color: #2563eb;
    border-color: #3b82f6;
    color: #ffffff;
}

QPushButton#primaryButton:hover {
    background-color: #3b82f6;
}

QPushButton#primaryButton:pressed {
    background-color: #1d4ed8;
}

QPushButton#dangerButton {
    background-color: #7f1d1d;
    border-color: #b91c1c;
    color: #fecaca;
}

QPushButton#dangerButton:hover {
    background-color: #991b1b;
}

QPushButton#segmentButton {
    background-color: #17233b;
    border: 1px solid #26354d;
    border-radius: 6px;
    padding: 5px 12px;
    font-size: 12px;
}

QPushButton#segmentButton:checked {
    background-color: #2563eb;
    border-color: #60a5fa;
    color: #ffffff;
}

QPushButton#modeButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 12.5px;
    font-weight: 700;
    color: #94a3b8;
}

QPushButton#modeButton:hover {
    color: #e2e8f0;
    background-color: #17233b;
}

QPushButton#modeButton:checked {
    background-color: #2563eb;
    border-color: #60a5fa;
    color: #ffffff;
}

QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {
    background-color: #0f172a;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 8px;
}

QComboBox:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: #60a5fa;
}

QComboBox QAbstractItemView {
    background-color: #131f37;
    color: #e2e8f0;
    selection-background-color: #2563eb;
    border: 1px solid #334155;
}

QListWidget, QTreeWidget, QPlainTextEdit, QTextBrowser {
    background-color: #0c1425;
    color: #e2e8f0;
    border: 1px solid #1e293b;
    border-radius: 8px;
    outline: none;
}

QListWidget::item {
    border-radius: 6px;
    padding: 5px 6px;
    margin: 2px 3px;
}

QListWidget::item:selected {
    background-color: #1e3a8a;
    border: 1px solid #60a5fa;
}

QListWidget::item:hover:!selected {
    background-color: #172542;
}

QCheckBox {
    spacing: 8px;
    color: #cbd5e1;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0f172a;
}

QCheckBox::indicator:checked {
    background-color: #2563eb;
    border-color: #60a5fa;
}

QProgressBar {
    background-color: #1e293b;
    border: none;
    border-radius: 4px;
    height: 7px;
    text-align: center;
}

QProgressBar::chunk {
    background-color: #3b82f6;
    border-radius: 4px;
}

QTabWidget::pane {
    border: 1px solid #1e293b;
    border-radius: 8px;
    background-color: #0c1425;
}

QTabBar::tab {
    background-color: #131f37;
    color: #94a3b8;
    border: 1px solid #1e293b;
    border-bottom: none;
    padding: 7px 14px;
    margin-right: 4px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #1e293b;
    color: #ffffff;
    border-color: #334155;
}

QScrollBar:vertical {
    background: #0c1425;
    width: 9px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #334155;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #475569;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}

QScrollBar:horizontal {
    background: #0c1425;
    height: 9px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background: #334155;
    border-radius: 4px;
    min-width: 24px;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
"""
