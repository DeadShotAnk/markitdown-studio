"""Tests for MarkItDownService and batch path/collision logic."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import openpyxl
import pymupdf
from PIL import Image, ImageDraw
from pptx import Presentation

from markitdown_app.converter import (
    ConversionOptions,
    MarkItDownService,
    apply_collision_policy,
    collect_input_files,
    is_url,
    resolve_output_path,
    suggest_url_filename,
)
from markitdown_app.pdf_converter import polish_pdf_markdown


def test_url_detection_and_filename_sanitization() -> None:
    assert is_url("https://github.com/microsoft/markitdown")
    assert is_url("http://example.com/page?a=1&b=2")
    assert not is_url("C:\\docs\\sample.pdf")

    filename = suggest_url_filename("https://example.com/docs/intro?q=a:b")
    assert filename.endswith(".md")
    assert ":" not in filename
    assert "?" not in filename


def test_collect_input_files_dedup_and_skip_temp_office(tmp_path: Path) -> None:
    sub = tmp_path / "docs"
    sub.mkdir()
    a = sub / "report.txt"
    temp_lock = sub / "~$report.docx"
    a.write_text("hello", encoding="utf-8")
    temp_lock.write_text("lock", encoding="utf-8")

    items = collect_input_files([tmp_path, a])
    assert len(items) == 1
    assert items[0][0].resolve() == a.resolve()
    assert items[0][1] == tmp_path


def test_collision_policies(tmp_path: Path) -> None:
    target = tmp_path / "sample.md"
    target.write_text("existing", encoding="utf-8")

    path_skip, should_skip = apply_collision_policy(target, "skip")
    assert should_skip is True
    assert path_skip == target

    path_overwrite, should_skip = apply_collision_policy(target, "overwrite")
    assert should_skip is False
    assert path_overwrite == target

    path_rename, should_skip = apply_collision_policy(target, "rename")
    assert should_skip is False
    assert path_rename == tmp_path / "sample (1).md"


def test_resolve_output_path_preserves_folder_structure(tmp_path: Path) -> None:
    src_root = tmp_path / "incoming"
    nested = src_root / "2026" / "q1"
    nested.mkdir(parents=True)
    src_file = nested / "notes.html"
    src_file.write_text("<h1>Hi</h1>", encoding="utf-8")

    out_root = tmp_path / "exported"
    opts = ConversionOptions(
        output_mode="directory",
        output_dir=out_root,
        preserve_structure=True,
    )
    resolved = resolve_output_path(str(src_file), src_root, opts)
    assert resolved == out_root / "incoming" / "2026" / "q1" / "notes.md"


def test_convert_multiple_formats(tmp_path: Path) -> None:
    service = MarkItDownService()
    out_dir = tmp_path / "out"
    opts = ConversionOptions(output_mode="directory", output_dir=out_dir)

    html_file = tmp_path / "page.html"
    html_file.write_text("<h1>Title</h1><p>Hello <b>world</b>.</p>", encoding="utf-8")

    csv_file = tmp_path / "data.csv"
    csv_file.write_text("name,score\nAlice,95\nBob,88\n", encoding="utf-8")

    ipynb_file = tmp_path / "nb.ipynb"
    ipynb_file.write_text(
        json.dumps(
            {
                "cells": [
                    {"cell_type": "markdown", "source": ["# Notebook Header"]},
                    {"cell_type": "code", "source": ["print(1 + 1)"]},
                ],
                "metadata": {},
                "nbformat": 4,
                "nbformat_minor": 5,
            }
        ),
        encoding="utf-8",
    )

    xlsx_file = tmp_path / "sheet.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Metrics"
    ws.append(["Item", "Count"])
    ws.append(["Apples", 12])
    wb.save(xlsx_file)

    pptx_file = tmp_path / "deck.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Quarterly Review"
    prs.save(pptx_file)

    zip_file = tmp_path / "bundle.zip"
    with zipfile.ZipFile(zip_file, "w") as zf:
        zf.write(html_file, arcname="inner/page.html")
        zf.write(csv_file, arcname="inner/data.csv")

    for src in (html_file, csv_file, ipynb_file, xlsx_file, pptx_file, zip_file):
        res = service.convert_item(str(src), options=opts)
        assert res.status == "done", f"{src.name} failed: {res.error}"
        assert res.output_path is not None and res.output_path.exists()
        assert res.markdown.strip() != ""

    assert "Title" in (out_dir / "page.md").read_text(encoding="utf-8")
    assert "Alice" in (out_dir / "data.md").read_text(encoding="utf-8")
    assert "Notebook Header" in (out_dir / "nb.md").read_text(encoding="utf-8")
    assert "Apples" in (out_dir / "sheet.md").read_text(encoding="utf-8")
    assert "Quarterly Review" in (out_dir / "deck.md").read_text(encoding="utf-8")
    assert "Alice" in (out_dir / "bundle.md").read_text(encoding="utf-8")


def test_missing_file_returns_error_result(tmp_path: Path) -> None:
    service = MarkItDownService()
    res = service.convert_item(str(tmp_path / "does_not_exist.pdf"))
    assert res.status == "error"
    assert res.error is not None


def test_enhanced_pdf_preserves_structure_and_links(tmp_path: Path) -> None:
    pdf_path = tmp_path / "guide.pdf"
    doc = pymupdf.open()
    for page_num in (1, 2):
        page = doc.new_page(width=595, height=842)
        if page_num == 1:
            page.insert_text((50, 70), "Setup Guide Overview", fontsize=22)
            page.insert_text((50, 110), "This document explains how to configure providers.", fontsize=11)
            page.insert_text((65, 145), "• Install Node.js 20 or later", fontsize=11)
            page.insert_text((65, 165), "• Copy your unified API key", fontsize=11)
            link_rect = pymupdf.Rect(50, 190, 220, 210)
            page.insert_text((50, 204), "Project GitHub Repository", fontsize=11, color=(0, 0, 1))
            page.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": link_rect,
                    "uri": "https://github.com/tashfeenahmed/freellmapi",
                }
            )
            # Simple bordered table with long cells (>30 chars)
            x0, x1, x2 = 50, 200, 540
            ys = [240, 265, 295, 325]
            for y in ys:
                page.draw_line((x0, y), (x2, y))
            for x in (x0, x1, x2):
                page.draw_line((x, ys[0]), (x, ys[-1]))
            page.insert_text((56, 257), "Provider", fontsize=10)
            page.insert_text((206, 257), "Notes", fontsize=10)
            page.insert_text((56, 284), "Google AI Studio", fontsize=10)
            page.insert_text((206, 284), "Click Create API key for Gemini models access", fontsize=10)
            page.insert_text((56, 314), "OpenRouter", fontsize=10)
            page.insert_text((206, 314), "Provides access to free models marked :free", fontsize=10)
        else:
            page.insert_text((50, 70), "Troubleshooting", fontsize=18)
            page.insert_text((50, 110), "Check that the local server is running.", fontsize=11)
        page.insert_text((260, 810), f"Page {page_num} of 2", fontsize=9)
    doc.save(pdf_path)
    doc.close()

    service = MarkItDownService()
    res = service.convert_item(
        str(pdf_path),
        options=ConversionOptions(output_mode="alongside", enhanced_pdf=True, auto_save=False),
    )
    assert res.status == "done", res.error
    md = res.markdown
    assert "Setup Guide Overview" in md
    assert "Troubleshooting" in md
    assert "Google AI Studio" in md
    assert "https://github.com/tashfeenahmed/freellmapi" in md
    assert "\x0c" not in md
    assert "|" in md


def test_polish_pdf_markdown_cleans_tables_spacing_and_preserves_code() -> None:
    raw = (
        "Under **Assets** , click `setup.exe` .\n\n"
        "Copy from ( **Copy Key** ) and `no key needed` :\n\n"
        "<u>Plain underlined</u>\n\n"
        "|Provider|Notes|\n"
        "|---|---|\n"
        "|Mistral|Choose the free**Experiment**plan.<br>Open `settings.json`in `.claude`folder.|\n\n"
        "```\n"
        "Click**DoNotTouch**insideCode\n"
        "```"
    )
    cleaned = polish_pdf_markdown(raw)
    assert "Under **Assets**, click `setup.exe`." in cleaned
    assert "(**Copy Key**)" in cleaned
    assert "`no key needed`:" in cleaned
    assert "<u>" not in cleaned
    assert "Plain underlined" in cleaned
    assert "Choose the free **Experiment** plan. Open `settings.json` in `.claude` folder." in cleaned
    assert "<br>" not in cleaned
    assert "Click**DoNotTouch**insideCode" in cleaned


def test_enhanced_pdf_links_repeated_url_anchors(tmp_path: Path) -> None:
    pdf_path = tmp_path / "repeated_links.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 70), "Resources", fontsize=20)
    r1 = pymupdf.Rect(50, 100, 160, 120)
    page.insert_text((50, 114), "models page", fontsize=11)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": r1, "uri": "https://freellmapi.co/models"})
    r2 = pymupdf.Rect(50, 140, 180, 160)
    page.insert_text((50, 154), "Free model list", fontsize=11)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": r2, "uri": "https://freellmapi.co/models"})
    doc.save(pdf_path)
    doc.close()

    res = MarkItDownService().convert_item(
        str(pdf_path),
        options=ConversionOptions(enhanced_pdf=True, offline_ocr=False, auto_save=False),
    )
    assert res.status == "done", res.error
    assert "[models page](https://freellmapi.co/models)" in res.markdown
    assert "[Free model list](https://freellmapi.co/models)" in res.markdown


def test_offline_image_ocr_extracts_text(tmp_path: Path) -> None:
    img_path = tmp_path / "note.png"
    img = Image.new("RGB", (340, 90), "white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 30), "Hello MarkItDown", fill="black")
    img.save(img_path)

    res = MarkItDownService().convert_item(
        str(img_path),
        options=ConversionOptions(offline_ocr=True, auto_save=False),
    )
    assert res.status == "done", res.error
    assert "Hello" in res.markdown
    assert "MarkItDown" in res.markdown


def test_clean_html_strips_nav_and_footer(tmp_path: Path) -> None:
    html_path = tmp_path / "article.html"
    html_path.write_text(
        """
        <html>
          <head><title>Article Title</title><script>var x = 1;</script></head>
          <body>
            <nav><a href="/home">Home</a> | <a href="/pricing">Pricing</a></nav>
            <main>
              <h1>Main Article Heading</h1>
              <p>This is a detailed technical guide explaining how to configure local providers cleanly without boilerplate clutter in the output Markdown document.</p>
              <p>Second paragraph ensures main article passes the minimum content length threshold reliably.</p>
            </main>
            <footer>Copyright 2026 Noise Footer</footer>
          </body>
        </html>
        """,
        encoding="utf-8",
    )

    res = MarkItDownService().convert_item(
        str(html_path),
        options=ConversionOptions(clean_html=True, auto_save=False),
    )
    assert res.status == "done", res.error
    assert "# Main Article Heading" in res.markdown
    assert "Noise Footer" not in res.markdown
    assert "Pricing" not in res.markdown

