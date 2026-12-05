"""Application entry point for MarkItDown Studio."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow
from .ui.theme import APP_STYLESHEET
from .ui.web_window import WebStudioWindow
from .web_server import resolve_web_dist_dir


def main(argv: list[str] | None = None) -> int:
    """Launch MarkItDown Studio (WebEngine v0 UI by default, --classic for Qt Widgets)."""
    raw_args = list(sys.argv[1:] if argv is None else argv)
    use_classic = "--classic" in raw_args
    inputs = [arg for arg in raw_args if arg != "--classic"]

    app = QApplication(sys.argv[:1])
    app.setApplicationName("MarkItDown Studio")
    app.setOrganizationName("MarkItDownApp")

    web_ready = resolve_web_dist_dir().is_dir()
    if use_classic or not web_ready:
        app.setStyleSheet(APP_STYLESHEET)
        window = MainWindow(initial_inputs=inputs)
    else:
        window = WebStudioWindow(initial_inputs=inputs)

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
