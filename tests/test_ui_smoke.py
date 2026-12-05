"""Headless smoke tests for MainWindow and SettingsDialog."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from markitdown_app.converter import ConversionOptions
from markitdown_app.ui.main_window import MainWindow
from markitdown_app.ui.settings_dialog import SettingsDialog


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_main_window_loads_files_and_previews(tmp_path: Path) -> None:
    _get_app()
    sample = tmp_path / "hello.html"
    sample.write_text("<h2>MarkItDown UI</h2><p>Works!</p>", encoding="utf-8")

    window = MainWindow(initial_inputs=[str(sample)])
    assert window.queue_table.rowCount() == 1

    entry = window._selected_entry()
    assert entry is not None
    assert entry.status == "queued"

    # Simulate direct conversion through service + finish callback
    res = window._service.convert_item(
        entry.source,
        options=ConversionOptions(output_mode="alongside", auto_save=True),
    )
    window._on_worker_item_finished(entry.row_id, res)

    assert entry.status == "done"
    assert (tmp_path / "hello.md").exists()
    assert "MarkItDown UI" in window.raw_view.toPlainText()
    window.close()


def test_settings_dialog_roundtrip() -> None:
    _get_app()
    opts = ConversionOptions(
        preserve_structure=False,
        collision_policy="overwrite",
        enable_plugins=True,
        enhanced_pdf=False,
        offline_ocr=False,
        clean_html=False,
        auto_save=False,
    )
    dlg = SettingsDialog(opts)
    updated = dlg.apply_to(opts)
    assert updated.preserve_structure is False
    assert updated.collision_policy == "overwrite"
    assert updated.enable_plugins is True
    assert updated.enhanced_pdf is False
    assert updated.offline_ocr is False
    assert updated.clean_html is False
    assert updated.auto_save is False
    dlg.close()
