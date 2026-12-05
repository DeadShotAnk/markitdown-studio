"""Offline image OCR converter combining MarkItDown metadata with RapidOCR."""

from __future__ import annotations

import io
import threading
from typing import Any, BinaryIO, Optional

import numpy as np
from PIL import Image
from markitdown import DocumentConverter, DocumentConverterResult, StreamInfo
from markitdown.converters import ImageConverter

ACCEPTED_FILE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")
ACCEPTED_MIME_PREFIXES = (
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/bmp",
    "image/tiff",
)

_OCR_LOCK = threading.Lock()
_OCR_ENGINE: Any = None


def _get_ocr_engine() -> Any:
    """Lazily initialize and cache the offline RapidOCR engine."""
    global _OCR_ENGINE
    with _OCR_LOCK:
        if _OCR_ENGINE is None:
            from rapidocr import RapidOCR

            _OCR_ENGINE = RapidOCR()
        return _OCR_ENGINE


def extract_image_text(image_bytes: bytes) -> str:
    """Run offline OCR on image bytes and return recognized lines."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        rgb_img = img.convert("RGB")
        arr = np.array(rgb_img)

    engine = _get_ocr_engine()
    result = engine(arr)
    txts: Optional[tuple[str, ...]] = getattr(result, "txts", None)
    if not txts:
        return ""
    lines = [line.strip() for line in txts if line and line.strip()]
    return "\n".join(lines)


class EnhancedImageConverter(DocumentConverter):
    """Converts images using metadata/LLM (if configured) plus offline RapidOCR text extraction."""

    def __init__(self) -> None:
        self._base_converter = ImageConverter()

    def accepts(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> bool:
        mimetype = (stream_info.mimetype or "").lower()
        extension = (stream_info.extension or "").lower()
        if extension in ACCEPTED_FILE_EXTENSIONS:
            return True
        return any(mimetype.startswith(prefix) for prefix in ACCEPTED_MIME_PREFIXES)

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        cur_pos = file_stream.tell()
        image_bytes = file_stream.read()
        file_stream.seek(cur_pos)

        sections: list[str] = []

        if self._base_converter.accepts(file_stream, stream_info, **kwargs):
            base_res = self._base_converter.convert(file_stream, stream_info, **kwargs)
            file_stream.seek(cur_pos)
            if base_res.markdown and base_res.markdown.strip():
                sections.append(base_res.markdown.strip())

        try:
            ocr_text = extract_image_text(image_bytes)
        except Exception:
            ocr_text = ""

        if ocr_text:
            sections.append(f"## Extracted Text (OCR)\n\n{ocr_text}")

        return DocumentConverterResult(markdown="\n\n".join(sections).strip())
