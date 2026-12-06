# MarkItDown Studio

A Windows desktop application with a native PySide6 UI and portable Windows executable powered by [Microsoft MarkItDown](https://github.com/microsoft/markitdown), [PyMuPDF4LLM](https://github.com/pymupdf/PyMuPDF4LLM), and offline [RapidOCR](https://github.com/RapidAI/RapidOCR).

## Features
- **Combine to Master `.md` (AI Token Compact Mode)**: Merge converted batches of PDFs/documents into one master Markdown file while stripping redundant whitespace, table padding, HTML comments, and repeated edge boilerplate—reporting estimated token savings live.
- **Drag & drop** files or entire folders directly into the conversion queue.
- **URL conversion** for web pages and YouTube URLs (with automatic nav/footer boilerplate cleanup).
- **High-quality PDF conversion**: layout-aware extraction (`#` headings, lists, single-line Markdown tables, clickable link preservation, and markdown spacing cleanup) with offline OCR for scanned PDFs and automatic fallback.
- **Offline image OCR**: extracts text from `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, and `.tiff` files using bundled `RapidOCR` models—no API key required.
- **All `markitdown[all]` local formats**: PDF, DOCX, PPTX, XLSX/XLS, EPUB, HTML, CSV, JSON, XML, IPYNB, MSG, ZIP archives, images, and audio.
- **Split-pane live preview**: switch between Rendered Markdown, Raw `.md`, or Split view, with one-click Copy and Save As.
- **Flexible output options**: save `.md` alongside each source file or export to a target folder (optionally preserving folder hierarchy) with Rename / Overwrite / Skip collision policies.

## Portable Download (Windows)
1. Download `MarkItDownStudio-v0.3.1-win64-portable.zip` from **Releases**.
2. Extract the ZIP folder anywhere on your PC.
3. Run `MarkItDownStudio\MarkItDownStudio.exe` (keep `_internal\` in the same folder next to the `.exe`).

## Run from Source
```powershell
# 1. Build the static frontend UI (Node.js 20+)
cd web
npm install --legacy-peer-deps
npm run build
cd ..

# 2. Set up Python environment and launch
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e . --no-build-isolation --no-deps
python run_app.py
```

*(Pass `--classic` to `python run_app.py --classic` if you want the pure Qt Widgets fallback UI.)*

## Run Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Build Windows Executable Locally
```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm markitdown_app.spec
```
The compiled executable is created at `dist\MarkItDownStudio\MarkItDownStudio.exe`.
