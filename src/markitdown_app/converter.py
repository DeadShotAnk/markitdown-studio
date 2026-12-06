"""Core MarkItDown conversion service and batch output path utilities."""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Literal, Optional
from urllib.parse import urlparse

from markitdown import (
    FileConversionException,
    MarkItDown,
    MissingDependencyException,
    ResourceLimitExceeded,
    UnsupportedFormatException,
)

from .html_converter import EnhancedHtmlConverter
from .image_ocr_converter import EnhancedImageConverter
from .pdf_converter import EnhancedPdfConverter

OutputMode = Literal["alongside", "directory"]
CollisionPolicy = Literal["rename", "overwrite", "skip"]

DEFAULT_CONVERSION_RULES: tuple[str, ...] = (
    "PDF Layout Engine",
    "Offline OCR",
    "Clean HTML",
    "Default MarkItDown",
)

SUPPORTED_FORMAT_GROUPS: list[tuple[str, str]] = [
    (
        "Documents",
        "PDF (.pdf via layout-aware PyMuPDF4LLM + offline OCR), Word (.docx), PowerPoint (.pptx), EPUB (.epub), Outlook (.msg)",
    ),
    ("Spreadsheets & Data", "Excel (.xlsx, .xls), CSV (.csv), JSON (.json), XML (.xml)"),
    (
        "Web & Code",
        "HTML (.html, .htm with clean article extraction), Jupyter Notebooks (.ipynb), RSS/Atom feeds, plain text & code",
    ),
    ("Archives", "ZIP archives (.zip — recursively converts supported inner files)"),
    (
        "Media & URLs",
        "Images (.jpg, .png, .webp, .bmp, .tiff with offline RapidOCR), Audio (.wav, .mp3, .m4a, .mp4), Web & YouTube URLs",
    ),
]

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


@dataclass(slots=True)
class ConversionOptions:
    """User-configurable conversion and output behavior."""

    output_mode: OutputMode = "alongside"
    output_dir: Optional[Path] = None
    preserve_structure: bool = True
    collision_policy: CollisionPolicy = "rename"
    enable_plugins: bool = False
    enhanced_pdf: bool = True
    offline_ocr: bool = True
    clean_html: bool = True
    rules: tuple[str, ...] = DEFAULT_CONVERSION_RULES
    exiftool_path: Optional[str] = None
    auto_save: bool = True
    compact_for_ai: bool = True


@dataclass(slots=True)
class ConversionResult:
    """Outcome of converting a single file or URL."""

    source: str
    is_url: bool
    status: Literal["done", "skipped", "error"]
    markdown: str = ""
    title: Optional[str] = None
    output_path: Optional[Path] = None
    warning: Optional[str] = None
    error: Optional[str] = None
    duration_ms: int = 0


def is_url(value: str) -> bool:
    """Return True if the source string looks like an HTTP(S) URL."""
    parsed = urlparse(value.strip())
    return parsed.scheme.lower() in {"http", "https"} and bool(parsed.netloc)


def sanitize_filename(name: str, fallback: str = "converted") -> str:
    """Sanitize a string into a safe Windows filename stem."""
    cleaned = _INVALID_FILENAME_CHARS.sub("_", name).strip(" .")
    if not cleaned:
        return fallback
    return cleaned[:120]


def suggest_url_filename(url: str) -> str:
    """Generate a readable .md filename from a URL."""
    parsed = urlparse(url.strip())
    path_part = parsed.path.strip("/").replace("/", "_")
    raw_stem = f"{parsed.netloc}_{path_part}" if path_part else parsed.netloc
    return f"{sanitize_filename(raw_stem, fallback='webpage')}.md"


def collect_input_files(paths: Iterable[Path]) -> list[tuple[Path, Optional[Path]]]:
    """Expand files and folders into a deduplicated list of (file_path, root_dir)."""
    collected: list[tuple[Path, Optional[Path]]] = []
    seen: set[Path] = set()

    for raw_path in paths:
        path = Path(raw_path)
        if not path.exists():
            continue

        if path.is_file():
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                collected.append((path, None))
            continue

        if path.is_dir():
            root_dir = path
            for child in sorted(path.rglob("*")):
                if not child.is_file():
                    continue
                # Skip temporary Office lock files
                if child.name.startswith("~$"):
                    continue
                resolved = child.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    collected.append((child, root_dir))

    return collected


def resolve_output_path(
    source: str,
    root_dir: Optional[Path],
    options: ConversionOptions,
) -> Optional[Path]:
    """Compute the destination .md path before collision resolution."""
    if is_url(source):
        if options.output_dir is None:
            return None
        return options.output_dir / suggest_url_filename(source)

    src_path = Path(source)
    md_name = f"{src_path.stem}.md"

    if options.output_mode == "directory" and options.output_dir is not None:
        if options.preserve_structure and root_dir is not None:
            try:
                rel_parent = src_path.parent.relative_to(root_dir)
                return options.output_dir / root_dir.name / rel_parent / md_name
            except ValueError:
                pass
        return options.output_dir / md_name

    return src_path.with_suffix(".md")


def apply_collision_policy(
    target_path: Path,
    policy: CollisionPolicy,
) -> tuple[Optional[Path], bool]:
    """Resolve existing output path collisions. Returns (path_to_write, should_skip)."""
    if not target_path.exists():
        return target_path, False

    if policy == "overwrite":
        return target_path, False

    if policy == "skip":
        return target_path, True

    stem = target_path.stem
    suffix = target_path.suffix or ".md"
    parent = target_path.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate, False
        counter += 1


def _build_empty_output_warning(source: str) -> Optional[str]:
    """Provide a helpful hint when MarkItDown succeeds with empty output."""
    if is_url(source):
        return "Conversion completed, but no text content was extracted from this URL."
    ext = Path(source).suffix.lower()
    if ext in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}:
        return (
            "No text or metadata extracted from this image."
        )
    if ext in {".wav", ".mp3", ".m4a", ".mp4"}:
        return (
            "No transcript/metadata extracted. Audio conversion may require ffmpeg/ExifTool "
            "or speech recognition support."
        )
    return "Conversion completed, but the output Markdown is empty."


class MarkItDownService:
    """Thread-safe wrapper around MarkItDown with cached engine instances."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engine: Optional[MarkItDown] = None
        self._engine_key: Optional[
            tuple[bool, bool, bool, bool, tuple[str, ...], Optional[str]]
        ] = None

    def get_engine(
        self,
        *,
        enable_plugins: bool = False,
        enhanced_pdf: bool = True,
        offline_ocr: bool = True,
        clean_html: bool = True,
        rules: tuple[str, ...] = DEFAULT_CONVERSION_RULES,
        exiftool_path: Optional[str] = None,
    ) -> MarkItDown:
        """Return a cached MarkItDown instance matching the requested configuration."""
        normalized_exiftool = exiftool_path.strip() if exiftool_path else None
        normalized_rules = tuple(rules) if rules else DEFAULT_CONVERSION_RULES
        key = (
            enable_plugins,
            enhanced_pdf,
            offline_ocr,
            clean_html,
            normalized_rules,
            normalized_exiftool,
        )
        with self._lock:
            if self._engine is None or self._engine_key != key:
                kwargs: dict[str, object] = {"enable_plugins": enable_plugins}
                if normalized_exiftool:
                    kwargs["exiftool_path"] = normalized_exiftool
                engine = MarkItDown(**kwargs)

                default_idx = (
                    normalized_rules.index("Default MarkItDown")
                    if "Default MarkItDown" in normalized_rules
                    else len(normalized_rules)
                )

                def _priority_for(rule_name: str, base_when_before: float, base_when_after: float) -> float:
                    if rule_name in normalized_rules:
                        idx = normalized_rules.index(rule_name)
                        return base_when_before + idx * 0.01 if idx < default_idx else base_when_after + idx * 0.01
                    return base_when_before

                if enhanced_pdf:
                    engine.register_converter(
                        EnhancedPdfConverter(use_ocr=offline_ocr),
                        priority=_priority_for("PDF Layout Engine", -2.0, 2.0),
                    )
                if offline_ocr:
                    engine.register_converter(
                        EnhancedImageConverter(),
                        priority=_priority_for("Offline OCR", -2.0, 2.0),
                    )
                if clean_html:
                    engine.register_converter(
                        EnhancedHtmlConverter(),
                        priority=_priority_for("Clean HTML", 5.0, 12.0),
                    )
                self._engine = engine
                self._engine_key = key
            return self._engine

    def convert_item(
        self,
        source: str,
        *,
        root_dir: Optional[Path] = None,
        options: Optional[ConversionOptions] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> ConversionResult:
        """Convert a local file or URL to Markdown and optionally save it to disk."""
        opts = options or ConversionOptions()
        url_mode = is_url(source)
        started = time.perf_counter()

        if cancel_check and cancel_check():
            return ConversionResult(
                source=source,
                is_url=url_mode,
                status="skipped",
                error="Cancelled before conversion started.",
            )

        if not url_mode and not Path(source).is_file():
            return ConversionResult(
                source=source,
                is_url=False,
                status="error",
                error=f"File not found: {source}",
            )

        planned_target = resolve_output_path(source, root_dir, opts)
        target_path: Optional[Path] = None
        if opts.auto_save and planned_target is not None:
            target_path, should_skip = apply_collision_policy(
                planned_target, opts.collision_policy
            )
            if should_skip:
                return ConversionResult(
                    source=source,
                    is_url=url_mode,
                    status="skipped",
                    output_path=target_path,
                    warning="Skipped because destination .md file already exists.",
                )

        try:
            engine = self.get_engine(
                enable_plugins=opts.enable_plugins,
                enhanced_pdf=opts.enhanced_pdf,
                offline_ocr=opts.offline_ocr,
                clean_html=opts.clean_html,
                rules=opts.rules,
                exiftool_path=opts.exiftool_path,
            )
            doc = engine.convert(source)
            markdown = doc.markdown or ""
            warning = _build_empty_output_warning(source) if not markdown.strip() else None

            if opts.auto_save and target_path is not None:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_text(markdown, encoding="utf-8")

            elapsed_ms = int((time.perf_counter() - started) * 1000)
            return ConversionResult(
                source=source,
                is_url=url_mode,
                status="done",
                markdown=markdown,
                title=getattr(doc, "title", None),
                output_path=target_path,
                warning=warning,
                duration_ms=elapsed_ms,
            )
        except UnsupportedFormatException as exc:
            error_msg = f"Unsupported format: {exc}"
        except MissingDependencyException as exc:
            error_msg = f"Missing dependency: {exc}"
        except ResourceLimitExceeded as exc:
            error_msg = f"Safety limit exceeded: {exc}"
        except FileConversionException as exc:
            error_msg = str(exc).strip() or "File conversion failed."
        except Exception as exc:
            error_msg = f"{type(exc).__name__}: {exc}"

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return ConversionResult(
            source=source,
            is_url=url_mode,
            status="error",
            error=error_msg,
            duration_ms=elapsed_ms,
        )
