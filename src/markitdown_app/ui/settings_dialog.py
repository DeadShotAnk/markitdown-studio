"""Settings and Supported Formats dialogs."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..converter import SUPPORTED_FORMAT_GROUPS, CollisionPolicy, ConversionOptions


class SettingsDialog(QDialog):
    """Modal dialog for conversion and output settings."""

    def __init__(self, options: ConversionOptions, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Conversion Settings")
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.auto_save_check = QCheckBox("Automatically save .md files during conversion")
        self.auto_save_check.setChecked(options.auto_save)
        form.addRow("Auto-save:", self.auto_save_check)

        self.preserve_structure_check = QCheckBox(
            "Preserve folder structure when exporting to a target folder"
        )
        self.preserve_structure_check.setChecked(options.preserve_structure)
        form.addRow("Folders:", self.preserve_structure_check)

        self.collision_combo = QComboBox()
        self.collision_combo.addItem("Rename (e.g. file (1).md)", "rename")
        self.collision_combo.addItem("Overwrite existing .md file", "overwrite")
        self.collision_combo.addItem("Skip if .md already exists", "skip")
        idx = self.collision_combo.findData(options.collision_policy)
        if idx >= 0:
            self.collision_combo.setCurrentIndex(idx)
        form.addRow("If .md exists:", self.collision_combo)

        self.enhanced_pdf_check = QCheckBox(
            "Use enhanced layout-aware PDF converter (headings, tables, lists, links)"
        )
        self.enhanced_pdf_check.setChecked(options.enhanced_pdf)
        form.addRow("PDF Engine:", self.enhanced_pdf_check)

        self.offline_ocr_check = QCheckBox(
            "Enable offline OCR (RapidOCR) for scanned PDFs and images"
        )
        self.offline_ocr_check.setChecked(options.offline_ocr)
        form.addRow("Offline OCR:", self.offline_ocr_check)

        self.clean_html_check = QCheckBox(
            "Strip navigation/footer boilerplate from HTML files and web pages"
        )
        self.clean_html_check.setChecked(options.clean_html)
        form.addRow("Web / HTML:", self.clean_html_check)

        self.plugins_check = QCheckBox("Enable installed 3rd-party markitdown plugins")
        self.plugins_check.setChecked(options.enable_plugins)
        form.addRow("Plugins:", self.plugins_check)

        exif_row = QHBoxLayout()
        self.exiftool_edit = QLineEdit(options.exiftool_path or "")
        self.exiftool_edit.setPlaceholderText("Optional path to exiftool.exe")
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse_exiftool)
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self.exiftool_edit.clear)
        exif_row.addWidget(self.exiftool_edit, 1)
        exif_row.addWidget(browse_btn)
        exif_row.addWidget(clear_btn)
        form.addRow("ExifTool path:", exif_row)

        layout.addLayout(form)

        note = QLabel(
            "Note: Image descriptions and audio transcription work best when optional tools "
            "(such as ExifTool or ffmpeg) are available."
        )
        note.setObjectName("MutedLabel")
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_exiftool(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select exiftool executable",
            "",
            "Executables (*.exe);;All Files (*.*)",
        )
        if selected:
            self.exiftool_edit.setText(selected)

    def apply_to(self, options: ConversionOptions) -> ConversionOptions:
        """Return updated ConversionOptions from current dialog fields."""
        policy: CollisionPolicy = self.collision_combo.currentData()
        exif_text = self.exiftool_edit.text().strip()
        return ConversionOptions(
            output_mode=options.output_mode,
            output_dir=options.output_dir,
            preserve_structure=self.preserve_structure_check.isChecked(),
            collision_policy=policy,
            enable_plugins=self.plugins_check.isChecked(),
            enhanced_pdf=self.enhanced_pdf_check.isChecked(),
            offline_ocr=self.offline_ocr_check.isChecked(),
            clean_html=self.clean_html_check.isChecked(),
            exiftool_path=exif_text or None,
            auto_save=self.auto_save_check.isChecked(),
        )


class SupportedFormatsDialog(QDialog):
    """Information dialog listing formats supported by MarkItDown."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Supported Formats (Microsoft MarkItDown)")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        intro = QLabel(
            "This app bundles Microsoft MarkItDown with all optional local format extras enabled:"
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        for group_name, desc in SUPPORTED_FORMAT_GROUPS:
            title = QLabel(group_name)
            title.setObjectName("SectionTitle")
            body = QLabel(desc)
            body.setObjectName("MutedLabel")
            body.setWordWrap(True)
            layout.addWidget(title)
            layout.addWidget(body)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
