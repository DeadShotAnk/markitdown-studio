"""PySide6 QWebEngineView desktop window hosting the v0 React UI."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QMainWindow

from .. import __version__
from ..converter import (
    DEFAULT_CONVERSION_RULES,
    ConversionOptions,
    MarkItDownService,
    collect_input_files,
    is_url,
)
from ..web_server import (
    DesktopBridgeCallbacks,
    LocalStudioServer,
    serialize_local_item,
)


class _UiThreadDispatcher(QObject):
    """Marshals blocking dialog requests from HTTP worker threads onto the Qt UI thread."""

    _invoke = Signal(object, object, object)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._invoke.connect(self._execute, Qt.ConnectionType.BlockingQueuedConnection)

    def call(self, fn: Callable[[], Any]) -> Any:
        box: dict[str, Any] = {}
        done = threading.Event()
        self._invoke.emit(fn, box, done)
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("result")

    @Slot(object, object, object)
    def _execute(self, fn: Callable[[], Any], box: dict[str, Any], done: threading.Event) -> None:
        try:
            box["result"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            done.set()


class StudioWebView(QWebEngineView):
    """QWebEngineView that intercepts native OS drag-and-drop to preserve full paths."""

    local_paths_dropped = Signal(list)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            paths = [
                Path(u.toLocalFile())
                for u in event.mimeData().urls()
                if u.isLocalFile()
            ]
            if paths:
                self.local_paths_dropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)


class WebStudioWindow(QMainWindow):
    """Desktop shell embedding the compiled v0 Next.js UI over a local HTTP bridge."""

    def __init__(self, initial_inputs: Optional[list[str]] = None) -> None:
        super().__init__()
        self.setWindowTitle(f"MarkItDown Studio v{__version__}")
        self.resize(1340, 860)

        from PySide6.QtCore import QSettings

        self._settings = QSettings("MarkItDownApp", "MarkItDownDesktop")
        self._options_lock = threading.Lock()
        self._options = self._load_options()
        self._service = MarkItDownService()
        self._dispatcher = _UiThreadDispatcher(self)
        self._initial_inputs = initial_inputs or []

        callbacks = DesktopBridgeCallbacks(
            get_options=self._get_options,
            set_options=self._set_options,
            pick_files=lambda: self._dispatcher.call(self._dialog_pick_files),
            pick_folder=lambda: self._dispatcher.call(self._dialog_pick_folder),
            pick_output_folder=lambda: self._dispatcher.call(self._dialog_pick_output_folder),
            pick_save_file=lambda name, _md: self._dispatcher.call(
                lambda: self._dialog_save_file(name)
            ),
            open_path=lambda p: self._dispatcher.call(lambda: self._open_local_path(p)),
        )
        self._server = LocalStudioServer(service=self._service, callbacks=callbacks)
        base_url = self._server.start()

        self.web_view = StudioWebView(self)
        self.web_view.local_paths_dropped.connect(self._on_native_paths_dropped)
        self.web_view.loadFinished.connect(self._on_page_loaded)
        self.setCentralWidget(self.web_view)
        self.web_view.setUrl(QUrl(base_url))

    def _load_options(self) -> ConversionOptions:
        output_dir_raw = self._settings.value("output_dir", "", str)
        output_dir = Path(output_dir_raw) if output_dir_raw else None
        output_mode = self._settings.value("output_mode", "alongside", str)
        if output_mode not in ("alongside", "directory"):
            output_mode = "alongside"
        collision = self._settings.value("collision_policy", "rename", str)
        if collision not in ("rename", "overwrite", "skip"):
            collision = "rename"
        raw_rules = self._settings.value("rules", list(DEFAULT_CONVERSION_RULES))
        if isinstance(raw_rules, list) and all(isinstance(r, str) for r in raw_rules):
            rules = tuple(raw_rules)
        else:
            rules = DEFAULT_CONVERSION_RULES
        exif_raw = self._settings.value("exiftool_path", "", str)
        return ConversionOptions(
            output_mode=output_mode,  # type: ignore[arg-type]
            output_dir=output_dir,
            preserve_structure=self._settings.value("preserve_structure", True, bool),
            collision_policy=collision,  # type: ignore[arg-type]
            enable_plugins=self._settings.value("enable_plugins", False, bool),
            enhanced_pdf=self._settings.value("enhanced_pdf", True, bool),
            offline_ocr=self._settings.value("offline_ocr", True, bool),
            clean_html=self._settings.value("clean_html", True, bool),
            rules=rules,
            exiftool_path=exif_raw or None,
            auto_save=self._settings.value("auto_save", True, bool),
            compact_for_ai=self._settings.value("compact_for_ai", True, bool),
        )

    def _save_options(self, opts: ConversionOptions) -> None:
        self._settings.setValue("output_mode", opts.output_mode)
        self._settings.setValue("output_dir", str(opts.output_dir) if opts.output_dir else "")
        self._settings.setValue("preserve_structure", opts.preserve_structure)
        self._settings.setValue("collision_policy", opts.collision_policy)
        self._settings.setValue("enable_plugins", opts.enable_plugins)
        self._settings.setValue("enhanced_pdf", opts.enhanced_pdf)
        self._settings.setValue("offline_ocr", opts.offline_ocr)
        self._settings.setValue("clean_html", opts.clean_html)
        self._settings.setValue("rules", list(opts.rules))
        self._settings.setValue("exiftool_path", opts.exiftool_path or "")
        self._settings.setValue("auto_save", opts.auto_save)
        self._settings.setValue("compact_for_ai", opts.compact_for_ai)

    def _get_options(self) -> ConversionOptions:
        with self._options_lock:
            return self._options

    def _set_options(self, opts: ConversionOptions) -> None:
        with self._options_lock:
            self._options = opts
            self._save_options(opts)

    def _dialog_pick_files(self) -> list[Path]:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Files to Convert to Markdown",
            "",
            "All Files (*.*)",
        )
        return [Path(f) for f in files]

    def _dialog_pick_folder(self) -> Optional[Path]:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Folder to Convert Recursively",
        )
        return Path(folder) if folder else None

    def _dialog_pick_output_folder(self) -> Optional[Path]:
        opts = self._get_options()
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Output Folder",
            str(opts.output_dir) if opts.output_dir else "",
        )
        return Path(folder) if folder else None

    def _dialog_save_file(self, suggested_name: str) -> Optional[Path]:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Markdown File",
            suggested_name,
            "Markdown Files (*.md);;Text Files (*.txt);;All Files (*.*)",
        )
        return Path(selected) if selected else None

    def _open_local_path(self, target: Path) -> None:
        if target.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _on_native_paths_dropped(self, paths: list[Path]) -> None:
        expanded = collect_input_files(paths)
        if not expanded:
            return
        payload = [serialize_local_item(p, r) for p, r in expanded]
        js = f"window.__markitdownAddItems && window.__markitdownAddItems({json.dumps(payload)});"
        self.web_view.page().runJavaScript(js)

    def _on_page_loaded(self, ok: bool) -> None:
        if not ok or not self._initial_inputs:
            return
        items: list[dict[str, Any]] = []
        local_paths: list[Path] = []
        for raw in self._initial_inputs:
            if is_url(raw):
                items.append(
                    {
                        "source": raw.strip(),
                        "name": raw.strip(),
                        "type": "URL",
                        "size": "Web page",
                        "rootDir": None,
                        "isUrl": True,
                    }
                )
            else:
                local_paths.append(Path(raw))
        if local_paths:
            for p, r in collect_input_files(local_paths):
                items.append(serialize_local_item(p, r))
        self._initial_inputs = []
        if items:
            js = f"window.__markitdownAddItems && window.__markitdownAddItems({json.dumps(items)});"
            self.web_view.page().runJavaScript(js)

    def closeEvent(self, event) -> None:
        self._server.stop()
        super().closeEvent(event)
