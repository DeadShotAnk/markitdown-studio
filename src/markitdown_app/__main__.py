"""Application entry point for MarkItDown Studio."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow
from .ui.theme import APP_STYLESHEET


def main(argv: list[str] | None = None) -> int:
    """Launch the MarkItDown Studio desktop application."""
    args = list(sys.argv[1:] if argv is None else argv)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("MarkItDown Studio")
    app.setOrganizationName("MarkItDownApp")
    app.setStyleSheet(APP_STYLESHEET)

    window = MainWindow(initial_inputs=args)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
