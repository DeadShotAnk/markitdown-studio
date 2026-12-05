# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for MarkItDown Studio (Windows desktop executable)."""

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

datas = []
binaries = []
hiddenimports = []

for pkg in (
    "magika",
    "markitdown",
    "onnxruntime",
    "certifi",
    "charset_normalizer",
    "pymupdf",
    "pymupdf4llm",
    "rapidocr",
):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += ["pymupdf_layout"]

for pkg in (
    "mammoth",
    "pptx",
    "pdfminer",
    "pdfplumber",
    "openpyxl",
    "xlrd",
    "speech_recognition",
    "networkx",
    "tabulate",
    "yaml",
    "psutil",
    "pyclipper",
    "shapely",
    "omegaconf",
    "colorlog",
    "cv2",
):
    datas += collect_data_files(pkg)
    hiddenimports += collect_submodules(pkg)

a = Analysis(
    ["run_app.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.Qt3DInput",
        "PySide6.Qt3DLogic",
        "PySide6.Qt3DExtras",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "tkinter",
        "pytest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MarkItDownStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MarkItDownStudio",
)
