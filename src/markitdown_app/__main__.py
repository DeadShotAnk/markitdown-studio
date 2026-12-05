"""Application entry point for MarkItDown Studio."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow
from .ui.theme import APP_STYLESHEET
from .ui.web_window import WebStudioWindow
from .web_server import resolve_web_dist_dir


def _resolve_icon_path() -> Path | None:
    """Locate the bundled application icon in both frozen and source runs."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidates.extend([base / "assets" / "app_icon.ico", base / "assets" / "app_icon.png"])
    root = Path(__file__).resolve().parents[2]
    candidates.extend([root / "assets" / "app_icon.ico", root / "assets" / "app_icon.png"])
    for path in candidates:
        if path.is_file():
            return path
    return None


def main(argv: list[str] | None = None) -> int:
    """Launch MarkItDown Studio (WebEngine v0 UI by default, --classic for Qt Widgets)."""
    raw_args = list(sys.argv[1:] if argv is None else argv)
    use_classic = "--classic" in raw_args
    inputs = [arg for arg in raw_args if arg != "--classic"]

    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "MarkItDownApp.MarkItDownStudio"
            )
        except Exception:
            pass

    app = QApplication(sys.argv[:1])
    app.setApplicationName("MarkItDown Studio")
    app.setOrganizationName("MarkItDownApp")

    icon_path = _resolve_icon_path()
    app_icon = QIcon(str(icon_path)) if icon_path is not None else QIcon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    web_ready = resolve_web_dist_dir().is_dir()
    if use_classic or not web_ready:
        app.setStyleSheet(APP_STYLESHEET)
        window = MainWindow(initial_inputs=inputs)
    else:
        window = WebStudioWindow(initial_inputs=inputs)

    if not app_icon.isNull():
        window.setWindowIcon(app_icon)

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
