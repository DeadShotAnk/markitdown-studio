"""Main desktop window for MarkItDown Desktop."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..converter import (
    ConversionOptions,
    ConversionResult,
    MarkItDownService,
    collect_input_files,
    is_url,
)
from ..workers import BatchConversionWorker, QueueJob
from .drop_table import DropQueueTable
from .settings_dialog import SettingsDialog, SupportedFormatsDialog
from .theme import MARKDOWN_PREVIEW_CSS

QueueStatus = Literal["queued", "converting", "done", "skipped", "error"]

_STATUS_COLORS: dict[QueueStatus, str] = {
    "queued": "#9ba6b2",
    "converting": "#60a5fa",
    "done": "#4ade80",
    "skipped": "#facc15",
    "error": "#f87171",
}

_STATUS_LABELS: dict[QueueStatus, str] = {
    "queued": "Queued",
    "converting": "Converting...",
    "done": "Done",
    "skipped": "Skipped",
    "error": "Error",
}


@dataclass(slots=True)
class QueueEntry:
    """In-memory state for a single row in the conversion queue."""

    row_id: str
    source: str
    is_url: bool
    root_dir: Optional[Path] = None
    status: QueueStatus = "queued"
    result: Optional[ConversionResult] = None


class MainWindow(QMainWindow):
    """Main window combining drag-and-drop queue, batch execution, and Markdown preview."""

    def __init__(self, initial_inputs: Optional[list[str]] = None) -> None:
        super().__init__()
        self.setWindowTitle(f"MarkItDown Studio v{__version__}")
        self.resize(1240, 780)
        self.setAcceptDrops(True)

        self._settings = QSettings("MarkItDownApp", "MarkItDownDesktop")
        self._service = MarkItDownService()
        self._options = self._load_options()
        self._entries: dict[str, QueueEntry] = {}
        self._row_ids: list[str] = []
        self._worker: Optional[BatchConversionWorker] = None
        self._preview_mode: Literal["rendered", "raw", "split"] = "split"

        self._build_ui()
        self._sync_output_controls()
        self._update_summary()

        if initial_inputs:
            self._ingest_cli_inputs(initial_inputs)

    def _load_options(self) -> ConversionOptions:
        output_dir_raw = self._settings.value("output_dir", "", str)
        output_dir = Path(output_dir_raw) if output_dir_raw else None
        output_mode = self._settings.value("output_mode", "alongside", str)
        if output_mode not in ("alongside", "directory"):
            output_mode = "alongside"
        collision = self._settings.value("collision_policy", "rename", str)
        if collision not in ("rename", "overwrite", "skip"):
            collision = "rename"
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
            exiftool_path=exif_raw or None,
            auto_save=self._settings.value("auto_save", True, bool),
        )

    def _save_options(self) -> None:
        self._settings.setValue("output_mode", self._options.output_mode)
        self._settings.setValue(
            "output_dir", str(self._options.output_dir) if self._options.output_dir else ""
        )
        self._settings.setValue("preserve_structure", self._options.preserve_structure)
        self._settings.setValue("collision_policy", self._options.collision_policy)
        self._settings.setValue("enable_plugins", self._options.enable_plugins)
        self._settings.setValue("enhanced_pdf", self._options.enhanced_pdf)
        self._settings.setValue("offline_ocr", self._options.offline_ocr)
        self._settings.setValue("clean_html", self._options.clean_html)
        self._settings.setValue("exiftool_path", self._options.exiftool_path or "")
        self._settings.setValue("auto_save", self._options.auto_save)

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(14, 14, 14, 12)
        main_layout.setSpacing(10)

        # Top action card
        top_card = QFrame()
        top_card.setObjectName("Card")
        top_layout = QVBoxLayout(top_card)
        top_layout.setContentsMargins(12, 10, 12, 10)
        top_layout.setSpacing(8)

        # Row 1: Input buttons + URL input + utility buttons
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        self.add_files_btn = QPushButton("Add Files...")
        self.add_files_btn.clicked.connect(self._on_add_files)
        self.add_folder_btn = QPushButton("Add Folder...")
        self.add_folder_btn.clicked.connect(self._on_add_folder)

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText(
            "Paste a webpage or YouTube URL (https://...) and press Enter"
        )
        self.url_input.returnPressed.connect(self._on_add_url)

        self.add_url_btn = QPushButton("Add URL")
        self.add_url_btn.clicked.connect(self._on_add_url)

        self.formats_btn = QPushButton("Formats")
        self.formats_btn.clicked.connect(self._on_show_formats)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.clicked.connect(self._on_open_settings)

        row1.addWidget(self.add_files_btn)
        row1.addWidget(self.add_folder_btn)
        row1.addWidget(self.url_input, 1)
        row1.addWidget(self.add_url_btn)
        row1.addWidget(self.formats_btn)
        row1.addWidget(self.settings_btn)
        top_layout.addLayout(row1)

        # Row 2: Output destination controls
        row2 = QHBoxLayout()
        row2.setSpacing(10)

        out_label = QLabel("Output:")
        out_label.setObjectName("MutedLabel")

        self.radio_alongside = QRadioButton("Save .md next to source file")
        self.radio_folder = QRadioButton("Save to folder:")
        self.radio_alongside.toggled.connect(self._on_output_mode_changed)
        self.radio_folder.toggled.connect(self._on_output_mode_changed)

        self.output_dir_edit = QLineEdit()
        self.output_dir_edit.setReadOnly(True)
        self.output_dir_edit.setPlaceholderText("Select an output folder...")

        self.browse_out_btn = QPushButton("Browse...")
        self.browse_out_btn.clicked.connect(self._on_browse_output_dir)

        self.open_out_btn = QPushButton("Open Output Folder")
        self.open_out_btn.clicked.connect(self._on_open_output_dir)

        row2.addWidget(out_label)
        row2.addWidget(self.radio_alongside)
        row2.addWidget(self.radio_folder)
        row2.addWidget(self.output_dir_edit, 1)
        row2.addWidget(self.browse_out_btn)
        row2.addWidget(self.open_out_btn)
        top_layout.addLayout(row2)

        main_layout.addWidget(top_card)

        # Center splitter: Queue (left) + Preview (right)
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left pane: Queue
        left_card = QFrame()
        left_card.setObjectName("Card")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(12, 10, 12, 10)
        left_layout.setSpacing(8)

        queue_header = QHBoxLayout()
        queue_title = QLabel("Conversion Queue")
        queue_title.setObjectName("SectionTitle")
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("MutedLabel")

        self.clear_done_btn = QPushButton("Clear Done")
        self.clear_done_btn.clicked.connect(self._on_clear_done)
        self.clear_all_btn = QPushButton("Clear All")
        self.clear_all_btn.clicked.connect(self._on_clear_all)

        queue_header.addWidget(queue_title)
        queue_header.addWidget(self.summary_label, 1)
        queue_header.addWidget(self.clear_done_btn)
        queue_header.addWidget(self.clear_all_btn)
        left_layout.addLayout(queue_header)

        self.queue_table = DropQueueTable()
        self.queue_table.paths_dropped.connect(self.add_local_paths)
        self.queue_table.itemSelectionChanged.connect(self._on_selection_changed)
        self.queue_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_table.customContextMenuRequested.connect(self._on_table_context_menu)
        left_layout.addWidget(self.queue_table, 1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%v / %m")
        self.progress_bar.setVisible(False)
        left_layout.addWidget(self.progress_bar)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self.convert_btn = QPushButton("Convert Queue")
        self.convert_btn.setObjectName("PrimaryButton")
        self.convert_btn.clicked.connect(self._on_start_conversion)

        self.requeue_failed_btn = QPushButton("Retry Failed")
        self.requeue_failed_btn.clicked.connect(self._on_retry_failed)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._on_cancel_conversion)

        action_row.addWidget(self.convert_btn, 1)
        action_row.addWidget(self.requeue_failed_btn)
        action_row.addWidget(self.cancel_btn)
        left_layout.addLayout(action_row)

        splitter.addWidget(left_card)

        # Right pane: Markdown Inspector
        right_card = QFrame()
        right_card.setObjectName("Card")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(12, 10, 12, 10)
        right_layout.setSpacing(8)

        preview_header = QHBoxLayout()
        preview_header.setSpacing(6)

        self.preview_title = QLabel("Markdown Preview")
        self.preview_title.setObjectName("SectionTitle")

        self.btn_rendered = QPushButton("Rendered")
        self.btn_raw = QPushButton("Raw")
        self.btn_split = QPushButton("Split")
        for btn in (self.btn_rendered, self.btn_raw, self.btn_split):
            btn.setCheckable(True)

        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        self.view_group.addButton(self.btn_rendered)
        self.view_group.addButton(self.btn_raw)
        self.view_group.addButton(self.btn_split)
        self.btn_split.setChecked(True)
        self.btn_rendered.clicked.connect(lambda: self._set_preview_mode("rendered"))
        self.btn_raw.clicked.connect(lambda: self._set_preview_mode("raw"))
        self.btn_split.clicked.connect(lambda: self._set_preview_mode("split"))

        self.copy_btn = QPushButton("Copy Markdown")
        self.copy_btn.clicked.connect(self._on_copy_markdown)

        self.save_as_btn = QPushButton("Save As...")
        self.save_as_btn.clicked.connect(self._on_save_as)

        self.open_md_btn = QPushButton("Open .md")
        self.open_md_btn.clicked.connect(self._on_open_selected_md)

        preview_header.addWidget(self.preview_title, 1)
        preview_header.addWidget(self.btn_rendered)
        preview_header.addWidget(self.btn_raw)
        preview_header.addWidget(self.btn_split)
        preview_header.addWidget(self.copy_btn)
        preview_header.addWidget(self.save_as_btn)
        preview_header.addWidget(self.open_md_btn)
        right_layout.addLayout(preview_header)

        self.banner_label = QLabel("")
        self.banner_label.setWordWrap(True)
        self.banner_label.setVisible(False)
        right_layout.addWidget(self.banner_label)

        self.preview_splitter = QSplitter(Qt.Orientation.Vertical)
        self.rendered_view = QTextBrowser()
        self.rendered_view.setOpenExternalLinks(True)
        self.rendered_view.document().setDefaultStyleSheet(MARKDOWN_PREVIEW_CSS)
        self.rendered_view.setPlaceholderText(
            "Select a converted item on the left to preview rendered Markdown."
        )

        self.raw_view = QPlainTextEdit()
        self.raw_view.setObjectName("RawMarkdownEdit")
        self.raw_view.setReadOnly(True)
        self.raw_view.setPlaceholderText(
            "Raw Markdown source will appear here after conversion."
        )

        self.preview_splitter.addWidget(self.rendered_view)
        self.preview_splitter.addWidget(self.raw_view)
        self.preview_splitter.setSizes([380, 320])
        right_layout.addWidget(self.preview_splitter, 1)

        splitter.addWidget(right_card)
        splitter.setSizes([540, 680])
        main_layout.addWidget(splitter, 1)

        self.statusBar().showMessage("Ready — drop files, folders, or paste a URL to convert.")
        self._set_preview_mode("split")
        self._refresh_preview_actions(None)

    def _sync_output_controls(self) -> None:
        if self._options.output_mode == "directory":
            self.radio_folder.setChecked(True)
        else:
            self.radio_alongside.setChecked(True)
        self.output_dir_edit.setText(
            str(self._options.output_dir) if self._options.output_dir else ""
        )
        folder_mode = self.radio_folder.isChecked()
        self.output_dir_edit.setEnabled(folder_mode)
        self.browse_out_btn.setEnabled(folder_mode)
        self.open_out_btn.setEnabled(self._options.output_dir is not None)

    def _set_preview_mode(self, mode: Literal["rendered", "raw", "split"]) -> None:
        self._preview_mode = mode
        self.rendered_view.setVisible(mode in ("rendered", "split"))
        self.raw_view.setVisible(mode in ("raw", "split"))

    def _ingest_cli_inputs(self, raw_inputs: list[str]) -> None:
        local_paths: list[Path] = []
        for item in raw_inputs:
            if is_url(item):
                self._add_queue_entry(source=item.strip(), is_url_item=True)
            else:
                local_paths.append(Path(item))
        if local_paths:
            self.add_local_paths(local_paths)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            paths = [
                Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()
            ]
            if paths:
                self.add_local_paths(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _on_add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Files to Convert to Markdown",
            "",
            "All Files (*.*)",
        )
        if files:
            self.add_local_paths([Path(f) for f in files])

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Folder to Convert Recursively",
        )
        if folder:
            self.add_local_paths([Path(folder)])

    def _on_add_url(self) -> None:
        raw = self.url_input.text().strip()
        if not raw:
            return
        if not is_url(raw):
            QMessageBox.warning(
                self,
                "Invalid URL",
                "Please enter a valid http:// or https:// URL.",
            )
            return
        if self._add_queue_entry(source=raw, is_url_item=True):
            self.url_input.clear()
            self._update_summary()

    def add_local_paths(self, paths: list[Path]) -> None:
        """Expand dropped/selected files and folders and add them to the queue."""
        expanded = collect_input_files(paths)
        added = 0
        for file_path, root_dir in expanded:
            if self._add_queue_entry(
                source=str(file_path), is_url_item=False, root_dir=root_dir
            ):
                added += 1
        self._update_summary()
        if added:
            self.statusBar().showMessage(f"Added {added} item(s) to queue.")
        else:
            self.statusBar().showMessage("No new files added (already in queue or empty).")

    def _add_queue_entry(
        self,
        *,
        source: str,
        is_url_item: bool,
        root_dir: Optional[Path] = None,
    ) -> bool:
        normalized = source if is_url_item else str(Path(source).resolve())
        for existing in self._entries.values():
            existing_norm = (
                existing.source if existing.is_url else str(Path(existing.source).resolve())
            )
            if existing_norm == normalized:
                return False

        row_id = uuid.uuid4().hex
        entry = QueueEntry(
            row_id=row_id,
            source=source,
            is_url=is_url_item,
            root_dir=root_dir,
            status="queued",
        )
        self._entries[row_id] = entry
        self._row_ids.append(row_id)

        row_idx = self.queue_table.rowCount()
        self.queue_table.insertRow(row_idx)
        self._populate_row(row_idx, entry)

        if self.queue_table.currentRow() < 0:
            self.queue_table.selectRow(0)
        return True

    def _populate_row(self, row_idx: int, entry: QueueEntry) -> None:
        display_name = entry.source if entry.is_url else Path(entry.source).name
        type_label = "URL" if entry.is_url else (Path(entry.source).suffix.lower() or "FILE")
        output_label = "—"
        time_label = "—"

        if entry.result is not None:
            if entry.result.output_path is not None:
                output_label = entry.result.output_path.name
            elif entry.status == "done":
                output_label = "Preview only"
            if entry.result.duration_ms > 0:
                time_label = f"{entry.result.duration_ms} ms"

        src_item = QTableWidgetItem(display_name)
        src_item.setToolTip(entry.source)
        src_item.setData(Qt.ItemDataRole.UserRole, entry.row_id)

        type_item = QTableWidgetItem(type_label)
        status_item = QTableWidgetItem(_STATUS_LABELS[entry.status])
        status_item.setForeground(QColor(_STATUS_COLORS[entry.status]))

        out_item = QTableWidgetItem(output_label)
        if entry.result and entry.result.output_path:
            out_item.setToolTip(str(entry.result.output_path))

        time_item = QTableWidgetItem(time_label)

        self.queue_table.setItem(row_idx, 0, src_item)
        self.queue_table.setItem(row_idx, 1, type_item)
        self.queue_table.setItem(row_idx, 2, status_item)
        self.queue_table.setItem(row_idx, 3, out_item)
        self.queue_table.setItem(row_idx, 4, time_item)

    def _find_row_index(self, row_id: str) -> int:
        for row_idx in range(self.queue_table.rowCount()):
            item = self.queue_table.item(row_idx, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == row_id:
                return row_idx
        return -1

    def _selected_entry(self) -> Optional[QueueEntry]:
        row_idx = self.queue_table.currentRow()
        if row_idx < 0:
            return None
        item = self.queue_table.item(row_idx, 0)
        if not item:
            return None
        row_id = item.data(Qt.ItemDataRole.UserRole)
        return self._entries.get(row_id)

    def _on_selection_changed(self) -> None:
        self._render_entry_preview(self._selected_entry())

    def _render_entry_preview(self, entry: Optional[QueueEntry]) -> None:
        self._refresh_preview_actions(entry)
        self.banner_label.setVisible(False)

        if entry is None:
            self.preview_title.setText("Markdown Preview")
            self.rendered_view.clear()
            self.raw_view.clear()
            return

        label = entry.source if entry.is_url else Path(entry.source).name
        self.preview_title.setText(f"Preview — {label}")

        if entry.result is None:
            self.rendered_view.clear()
            self.raw_view.clear()
            return

        if entry.result.error:
            self.banner_label.setObjectName("BannerError")
            self.banner_label.setText(entry.result.error)
            self.banner_label.style().unpolish(self.banner_label)
            self.banner_label.style().polish(self.banner_label)
            self.banner_label.setVisible(True)
        elif entry.result.warning:
            self.banner_label.setObjectName("BannerWarning")
            self.banner_label.setText(entry.result.warning)
            self.banner_label.style().unpolish(self.banner_label)
            self.banner_label.style().polish(self.banner_label)
            self.banner_label.setVisible(True)

        md = entry.result.markdown or ""
        self.raw_view.setPlainText(md)
        self.rendered_view.setMarkdown(md)

    def _refresh_preview_actions(self, entry: Optional[QueueEntry]) -> None:
        has_md = bool(entry and entry.result and entry.status == "done")
        has_saved_file = bool(
            entry
            and entry.result
            and entry.result.output_path
            and entry.result.output_path.exists()
        )
        self.copy_btn.setEnabled(has_md)
        self.save_as_btn.setEnabled(has_md)
        self.open_md_btn.setEnabled(has_saved_file)

    def _on_output_mode_changed(self) -> None:
        self._options.output_mode = (
            "directory" if self.radio_folder.isChecked() else "alongside"
        )
        self._sync_output_controls()
        self._save_options()

    def _on_browse_output_dir(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Select Output Folder",
            str(self._options.output_dir) if self._options.output_dir else "",
        )
        if selected:
            self._options.output_dir = Path(selected)
            self._options.output_mode = "directory"
            self._sync_output_controls()
            self._save_options()

    def _on_open_output_dir(self) -> None:
        if self._options.output_dir and self._options.output_dir.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._options.output_dir)))

    def _on_open_settings(self) -> None:
        dlg = SettingsDialog(self._options, self)
        if dlg.exec():
            self._options = dlg.apply_to(self._options)
            self._save_options()
            self.statusBar().showMessage("Settings updated.")

    def _on_show_formats(self) -> None:
        dlg = SupportedFormatsDialog(self)
        dlg.exec()

    def _on_start_conversion(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        if (
            self._options.output_mode == "directory"
            and self._options.auto_save
            and self._options.output_dir is None
        ):
            QMessageBox.information(
                self,
                "Choose Output Folder",
                "Please select an output folder or switch to 'Save .md next to source file'.",
            )
            return

        jobs = [
            QueueJob(row_id=rid, source=self._entries[rid].source, root_dir=self._entries[rid].root_dir)
            for rid in self._row_ids
            if self._entries[rid].status == "queued"
        ]
        if not jobs:
            QMessageBox.information(
                self,
                "Nothing Queued",
                "Add files, folders, or URLs—or right-click an item to re-queue it.",
            )
            return

        self._set_busy(True)
        self.progress_bar.setMaximum(len(jobs))
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)

        self._worker = BatchConversionWorker(self._service, jobs, self._options, self)
        self._worker.item_started.connect(self._on_worker_item_started)
        self._worker.item_finished.connect(self._on_worker_item_finished)
        self._worker.progress_changed.connect(self._on_worker_progress)
        self._worker.batch_finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_cancel_conversion(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_cancel()
            self.cancel_btn.setEnabled(False)
            self.statusBar().showMessage("Cancelling after current item finishes...")

    def _on_worker_item_started(self, row_id: str) -> None:
        entry = self._entries.get(row_id)
        if not entry:
            return
        entry.status = "converting"
        row_idx = self._find_row_index(row_id)
        if row_idx >= 0:
            self._populate_row(row_idx, entry)
        name = entry.source if entry.is_url else Path(entry.source).name
        self.statusBar().showMessage(f"Converting {name}...")

    def _on_worker_item_finished(self, row_id: str, result: ConversionResult) -> None:
        entry = self._entries.get(row_id)
        if not entry:
            return
        entry.result = result
        entry.status = result.status
        row_idx = self._find_row_index(row_id)
        if row_idx >= 0:
            self._populate_row(row_idx, entry)

        if self._selected_entry() is entry:
            self._render_entry_preview(entry)
        self._update_summary()

    def _on_worker_progress(self, completed: int, total: int) -> None:
        self.progress_bar.setMaximum(max(total, 1))
        self.progress_bar.setValue(completed)

    def _on_worker_finished(self, cancelled: bool) -> None:
        self._set_busy(False)
        self._update_summary()
        if cancelled:
            self.statusBar().showMessage("Batch conversion cancelled.")
        else:
            self.statusBar().showMessage("Batch conversion finished.")

    def _set_busy(self, busy: bool) -> None:
        self.convert_btn.setEnabled(not busy)
        self.add_files_btn.setEnabled(not busy)
        self.add_folder_btn.setEnabled(not busy)
        self.add_url_btn.setEnabled(not busy)
        self.clear_all_btn.setEnabled(not busy)
        self.clear_done_btn.setEnabled(not busy)
        self.requeue_failed_btn.setEnabled(not busy)
        self.settings_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)

    def _update_summary(self) -> None:
        counts = {"queued": 0, "converting": 0, "done": 0, "skipped": 0, "error": 0}
        for entry in self._entries.values():
            counts[entry.status] += 1
        self.summary_label.setText(
            f"{counts['queued']} queued • {counts['done']} done • "
            f"{counts['skipped']} skipped • {counts['error']} errors"
        )
        self.requeue_failed_btn.setEnabled(
            counts["error"] > 0 and not (self._worker and self._worker.isRunning())
        )

    def _on_retry_failed(self) -> None:
        for row_idx, row_id in enumerate(self._row_ids):
            entry = self._entries[row_id]
            if entry.status == "error":
                entry.status = "queued"
                entry.result = None
                self._populate_row(row_idx, entry)
        self._update_summary()
        self._on_start_conversion()

    def _on_clear_done(self) -> None:
        keep_ids: list[str] = []
        for row_id in self._row_ids:
            entry = self._entries[row_id]
            if entry.status in ("done", "skipped"):
                del self._entries[row_id]
            else:
                keep_ids.append(row_id)
        self._row_ids = keep_ids
        self._rebuild_table()

    def _on_clear_all(self) -> None:
        self._entries.clear()
        self._row_ids.clear()
        self._rebuild_table()

    def _rebuild_table(self) -> None:
        self.queue_table.setRowCount(0)
        for row_idx, row_id in enumerate(self._row_ids):
            self.queue_table.insertRow(row_idx)
            self._populate_row(row_idx, self._entries[row_id])
        self._render_entry_preview(self._selected_entry())
        self._update_summary()

    def _on_table_context_menu(self, pos) -> None:
        item = self.queue_table.itemAt(pos)
        if not item:
            return
        row_idx = item.row()
        self.queue_table.selectRow(row_idx)
        entry = self._selected_entry()
        if entry is None:
            return

        menu = QMenu(self)
        requeue_act = QAction("Re-queue for Conversion", self)
        requeue_act.triggered.connect(lambda: self._requeue_entry(entry))
        menu.addAction(requeue_act)

        if entry.result and entry.result.output_path and entry.result.output_path.exists():
            open_md_act = QAction("Open Output .md File", self)
            open_md_act.triggered.connect(self._on_open_selected_md)
            menu.addAction(open_md_act)

        if not entry.is_url:
            open_src_act = QAction("Open Source Folder", self)
            open_src_act.triggered.connect(
                lambda: QDesktopServices.openUrl(
                    QUrl.fromLocalFile(str(Path(entry.source).parent))
                )
            )
            menu.addAction(open_src_act)

        menu.addSeparator()
        remove_act = QAction("Remove from Queue", self)
        remove_act.triggered.connect(lambda: self._remove_entry(entry.row_id))
        menu.addAction(remove_act)

        menu.exec(self.queue_table.viewport().mapToGlobal(pos))

    def _requeue_entry(self, entry: QueueEntry) -> None:
        if self._worker and self._worker.isRunning():
            return
        entry.status = "queued"
        entry.result = None
        row_idx = self._find_row_index(entry.row_id)
        if row_idx >= 0:
            self._populate_row(row_idx, entry)
        self._render_entry_preview(entry)
        self._update_summary()

    def _remove_entry(self, row_id: str) -> None:
        if self._worker and self._worker.isRunning():
            return
        self._entries.pop(row_id, None)
        self._row_ids = [rid for rid in self._row_ids if rid != row_id]
        self._rebuild_table()

    def _on_copy_markdown(self) -> None:
        entry = self._selected_entry()
        if not entry or not entry.result:
            return
        clipboard = QApplication.clipboard()
        clipboard.setText(entry.result.markdown)
        self.statusBar().showMessage("Copied Markdown to clipboard.", 3000)

    def _on_save_as(self) -> None:
        entry = self._selected_entry()
        if not entry or not entry.result:
            return
        default_name = (
            entry.result.output_path.name
            if entry.result.output_path
            else (
                "webpage.md"
                if entry.is_url
                else f"{Path(entry.source).stem}.md"
            )
        )
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Markdown File",
            default_name,
            "Markdown Files (*.md);;Text Files (*.txt);;All Files (*.*)",
        )
        if not selected:
            return
        target = Path(selected)
        target.write_text(entry.result.markdown, encoding="utf-8")
        entry.result.output_path = target
        row_idx = self._find_row_index(entry.row_id)
        if row_idx >= 0:
            self._populate_row(row_idx, entry)
        self._refresh_preview_actions(entry)
        self.statusBar().showMessage(f"Saved {target}", 4000)

    def _on_open_selected_md(self) -> None:
        entry = self._selected_entry()
        if (
            entry
            and entry.result
            and entry.result.output_path
            and entry.result.output_path.exists()
        ):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(entry.result.output_path)))

    def closeEvent(self, event) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_cancel()
            self._worker.wait(3000)
        super().closeEvent(event)
