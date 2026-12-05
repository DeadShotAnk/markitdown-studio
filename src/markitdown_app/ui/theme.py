"""Application stylesheet and Markdown preview styling."""

from __future__ import annotations

APP_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #11161d;
    color: #e6edf3;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e6edf3;
}

QFrame#Card {
    background-color: #161c24;
    border: 1px solid #26303d;
    border-radius: 10px;
}

QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 600;
    color: #f0f6fc;
}

QLabel#MutedLabel {
    color: #8b949e;
    font-size: 12px;
}

QLabel#BannerWarning {
    background-color: #2d2209;
    border: 1px solid #8a6214;
    border-radius: 6px;
    color: #f2cc60;
    padding: 6px 10px;
}

QLabel#BannerError {
    background-color: #2e1216;
    border: 1px solid #9e2a35;
    border-radius: 6px;
    color: #ff9ca3;
    padding: 6px 10px;
}

QPushButton {
    background-color: #212934;
    border: 1px solid #303a48;
    border-radius: 7px;
    padding: 6px 12px;
    color: #e6edf3;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #2a3442;
    border-color: #445266;
}

QPushButton:pressed {
    background-color: #1a2029;
}

QPushButton:disabled {
    background-color: #181d25;
    color: #5b6572;
    border-color: #222933;
}

QPushButton#PrimaryButton {
    background-color: #2563eb;
    border: 1px solid #3b82f6;
    color: #ffffff;
    font-weight: 600;
    padding: 7px 16px;
}

QPushButton#PrimaryButton:hover {
    background-color: #1d4ed8;
}

QPushButton#PrimaryButton:disabled {
    background-color: #1c2e4a;
    border-color: #243b61;
    color: #6f86ab;
}

QPushButton#DangerButton {
    background-color: #7f1d1d;
    border: 1px solid #991b1b;
    color: #fee2e2;
}

QPushButton#DangerButton:hover {
    background-color: #991b1b;
}

QPushButton:checked {
    background-color: #1e3a5f;
    border-color: #3b82f6;
    color: #ffffff;
}

QLineEdit, QComboBox {
    background-color: #0d1117;
    border: 1px solid #2b3544;
    border-radius: 7px;
    padding: 6px 10px;
    color: #e6edf3;
    selection-background-color: #2563eb;
}

QLineEdit:focus, QComboBox:focus {
    border-color: #3b82f6;
}

QTableWidget {
    background-color: #0d1117;
    border: 1px solid #26303d;
    border-radius: 8px;
    gridline-color: #1d2430;
    selection-background-color: #1c2d45;
    selection-color: #ffffff;
    outline: none;
}

QTableWidget::item {
    padding: 6px 8px;
    border-bottom: 1px solid #18202a;
}

QHeaderView::section {
    background-color: #161c24;
    color: #9ba6b2;
    border: none;
    border-bottom: 1px solid #26303d;
    padding: 7px 8px;
    font-weight: 600;
    font-size: 12px;
}

QPlainTextEdit, QTextBrowser {
    background-color: #0d1117;
    border: 1px solid #26303d;
    border-radius: 8px;
    padding: 10px;
    color: #e6edf3;
    selection-background-color: #2563eb;
}

QPlainTextEdit#RawMarkdownEdit {
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 12.5px;
}

QProgressBar {
    background-color: #0d1117;
    border: 1px solid #26303d;
    border-radius: 6px;
    text-align: center;
    height: 16px;
    font-size: 11px;
    color: #d0d7de;
}

QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}

QSplitter::handle {
    background-color: #202833;
    width: 3px;
}

QRadioButton, QCheckBox {
    spacing: 7px;
    color: #e6edf3;
}
"""

MARKDOWN_PREVIEW_CSS = """
body {
    color: #e6edf3;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
    line-height: 1.55;
}
h1, h2, h3, h4 {
    color: #f0f6fc;
    margin-top: 14px;
    margin-bottom: 6px;
}
code {
    background-color: #161b22;
    color: #93c5fd;
    padding: 2px 4px;
    font-family: "Cascadia Code", "Consolas", monospace;
}
pre {
    background-color: #161b22;
    padding: 10px;
    border: 1px solid #30363d;
    font-family: "Cascadia Code", "Consolas", monospace;
}
table {
    border-collapse: collapse;
    margin: 8px 0;
}
th, td {
    border: 1px solid #30363d;
    padding: 5px 8px;
}
th {
    background-color: #161b22;
}
blockquote {
    border-left: 3px solid #3b82f6;
    color: #9ba6b2;
    padding-left: 10px;
    margin-left: 2px;
}
a {
    color: #60a5fa;
}
"""
