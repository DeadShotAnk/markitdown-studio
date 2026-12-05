"""Layout-aware PDF converter for MarkItDown powered by PyMuPDF4LLM."""

from __future__ import annotations

import re
from typing import Any, BinaryIO

import pymupdf
import pymupdf4llm
from markitdown import DocumentConverter, DocumentConverterResult, StreamInfo

ACCEPTED_MIME_TYPE_PREFIXES = (
    "application/pdf",
    "application/x-pdf",
)

ACCEPTED_FILE_EXTENSIONS = (".pdf",)

_MD_LINK_SPAN_RE = re.compile(r"\[[^\]\n]+\]\([^\)\n]+\)")
_INLINE_SPAN_RE = re.compile(r"`[^`\n]+?`|\*\*[^*\n]+?\*\*")
_BOLD_OR_CODE_BEFORE_PUNCT_RE = re.compile(
    r"(\*\*[^*\n]+?\*\*|`[^`\n]+?`|\[[^\]\n]+\]\([^\)\n]+\))\s+([,.;:!?])"
)
_SPACE_INSIDE_PARENS_RE = re.compile(r"\(\s+(\*\*[^*\n]+?\*\*|`[^`\n]+?`)\s+\)")
_TABLE_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)


def _has_zip_signature(file_stream: BinaryIO) -> bool:
    """Peek at the first 4 bytes without moving the stream cursor."""
    cur_pos = file_stream.tell()
    try:
        header = file_stream.read(4)
        return header[:2] == b"PK"
    finally:
        file_stream.seek(cur_pos)


def _is_inside_markdown_link(text: str, pos: int) -> bool:
    """Return True if index pos falls inside an existing [label](url) span."""
    line_start = text.rfind("\n", 0, pos) + 1
    line_end = text.find("\n", pos)
    if line_end < 0:
        line_end = len(text)
    line = text[line_start:line_end]
    rel_pos = pos - line_start
    return any(m.start() <= rel_pos < m.end() for m in _MD_LINK_SPAN_RE.finditer(line))


def _replace_first_unlinked(markdown: str, anchor: str, uri: str) -> tuple[str, bool]:
    """Replace the first unlinked occurrence of anchor (or <u>anchor</u>) with [anchor](uri)."""
    u_wrapped = f"<u>{anchor}</u>"
    if u_wrapped in markdown:
        idx = markdown.find(u_wrapped)
        if idx >= 0 and not _is_inside_markdown_link(markdown, idx):
            return (
                markdown[:idx] + f"[{anchor}]({uri})" + markdown[idx + len(u_wrapped) :],
                True,
            )

    if len(anchor) < 4:
        return markdown, False

    pattern = re.compile(re.escape(anchor))
    for match in pattern.finditer(markdown):
        if _is_inside_markdown_link(markdown, match.start()):
            continue
        return (
            markdown[: match.start()]
            + f"[{anchor}]({uri})"
            + markdown[match.end() :],
            True,
        )

    return markdown, False


def _inject_pdf_links(doc: pymupdf.Document, markdown: str) -> str:
    """Preserve PDF URI link annotations in Markdown, including repeated URLs with distinct labels."""
    seen: set[tuple[str, str]] = set()
    extracted: list[tuple[str, str]] = []

    for page in doc:
        for link in page.get_links():
            if link.get("kind") != pymupdf.LINK_URI:
                continue
            uri = (link.get("uri") or "").strip()
            if not uri:
                continue
            rect = link.get("from")
            anchor = " ".join(page.get_textbox(rect).split()) if rect is not None else ""
            key = (anchor, uri)
            if key not in seen:
                seen.add(key)
                extracted.append(key)

    if not extracted:
        return markdown

    remaining: list[tuple[str, str]] = []
    for anchor, uri in extracted:
        if anchor:
            markdown, replaced = _replace_first_unlinked(markdown, anchor, uri)
            if replaced:
                continue
        if uri not in markdown:
            remaining.append((anchor, uri))

    extra_lines: list[str] = []
    seen_uris: set[str] = set()
    for anchor, uri in remaining:
        if uri in markdown or uri in seen_uris:
            continue
        seen_uris.add(uri)
        label = anchor or uri
        extra_lines.append(f"- [{label}]({uri})")

    if extra_lines:
        markdown = markdown.rstrip() + "\n\n## Links\n\n" + "\n".join(extra_lines)

    return markdown


def _space_around_inline_spans(line: str) -> str:
    """Insert missing spaces before/after paired **bold** and `code` spans left-to-right."""
    pieces: list[str] = []
    last_end = 0
    for match in _INLINE_SPAN_RE.finditer(line):
        start, end = match.span()
        pieces.append(line[last_end:start])
        if start > 0 and line[start - 1] in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789,:;)":
            if not (pieces and pieces[-1].endswith(" ")):
                pieces.append(" ")
        pieces.append(match.group(0))
        if end < len(line) and line[end] in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789(":
            pieces.append(" ")
        last_end = end
    pieces.append(line[last_end:])
    return "".join(pieces)


def _polish_line(line: str) -> str:
    """Clean spacing, table line breaks, and stray HTML underline tags on one non-code line."""
    if line.lstrip().startswith("|"):
        line = _TABLE_BR_RE.sub(" ", line)
        cells = line.split("|")
        cleaned_cells = [re.sub(r" {2,}", " ", c).strip() if c.strip() else "" for c in cells]
        line = "|".join(cleaned_cells)

    line = re.sub(r"</?u>", "", line)
    line = _space_around_inline_spans(line)
    line = _SPACE_INSIDE_PARENS_RE.sub(r"(\1)", line)
    line = _BOLD_OR_CODE_BEFORE_PUNCT_RE.sub(r"\1\2", line)
    return line


def polish_pdf_markdown(markdown: str) -> str:
    """Normalize layout-extracted Markdown without altering fenced code blocks."""
    out_lines: list[str] = []
    in_fence = False

    for raw_line in markdown.splitlines():
        stripped = raw_line.lstrip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            out_lines.append(raw_line)
            continue

        if in_fence:
            out_lines.append(raw_line)
        else:
            out_lines.append(_polish_line(raw_line))

    joined = "\n".join(out_lines)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


class EnhancedPdfConverter(DocumentConverter):
    """High-priority PDF converter using PyMuPDF4LLM for headings, tables, lists, OCR, and links."""

    def __init__(self, *, use_ocr: bool = True) -> None:
        self._use_ocr = use_ocr

    def accepts(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> bool:
        mimetype = (stream_info.mimetype or "").lower()
        extension = (stream_info.extension or "").lower()

        if extension in ACCEPTED_FILE_EXTENSIONS:
            return not _has_zip_signature(file_stream)

        return any(mimetype.startswith(prefix) for prefix in ACCEPTED_MIME_TYPE_PREFIXES) and not _has_zip_signature(
            file_stream
        )

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        pdf_bytes = file_stream.read()
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        try:
            title = (doc.metadata or {}).get("title") or None
            markdown = pymupdf4llm.to_markdown(
                doc,
                header=False,
                footer=False,
                page_separators=False,
                show_progress=False,
                use_ocr=self._use_ocr,
            )
            if markdown and markdown.strip():
                markdown = _inject_pdf_links(doc, markdown)
                markdown = polish_pdf_markdown(markdown)
        finally:
            doc.close()

        if not markdown or not markdown.strip():
            raise ValueError("PyMuPDF4LLM returned empty Markdown; falling back to default PDF converter.")

        return DocumentConverterResult(
            markdown=markdown,
            title=title.strip() if isinstance(title, str) and title.strip() else None,
        )
