"""Local HTTP static asset + JSON conversion API server for the Next.js WebEngine UI."""

from __future__ import annotations

import json
import mimetypes
import sys
import tempfile
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional

from . import __version__
from .combiner import combine_markdown_documents
from .converter import (
    DEFAULT_CONVERSION_RULES,
    ConversionOptions,
    MarkItDownService,
    apply_collision_policy,
    collect_input_files,
    is_url,
    resolve_output_path,
    sanitize_filename,
)

# Ensure common web asset types resolve reliably on Windows
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")


def resolve_web_dist_dir() -> Path:
    """Locate the static Next.js export directory both in source and PyInstaller builds."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidate = base / "web_out"
        if candidate.exists():
            return candidate
    project_root = Path(__file__).resolve().parents[2]
    return project_root / "web" / "out"


def _format_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    return f"{max(1, round(num_bytes / 1024))} KB"


def serialize_local_item(file_path: Path, root_dir: Optional[Path]) -> dict[str, Any]:
    """Serialize a local file entry for the React queue."""
    ext = file_path.suffix.lstrip(".").upper()[:5] or "FILE"
    try:
        size_str = _format_size(file_path.stat().st_size)
    except OSError:
        size_str = "File"
    return {
        "source": str(file_path),
        "name": file_path.name,
        "type": ext,
        "size": size_str,
        "rootDir": str(root_dir) if root_dir is not None else None,
        "isUrl": False,
    }


def serialize_options(options: ConversionOptions) -> dict[str, Any]:
    """Convert ConversionOptions into JSON-safe dict for the frontend."""
    return {
        "outputMode": options.output_mode,
        "outputDir": str(options.output_dir) if options.output_dir else "",
        "preserveStructure": options.preserve_structure,
        "collisionPolicy": options.collision_policy,
        "enablePlugins": options.enable_plugins,
        "enhancedPdf": options.enhanced_pdf,
        "offlineOcr": options.offline_ocr,
        "cleanHtml": options.clean_html,
        "rules": list(options.rules or DEFAULT_CONVERSION_RULES),
        "exiftoolPath": options.exiftool_path or "",
        "autoSave": options.auto_save,
        "compactForAi": options.compact_for_ai,
    }


def apply_options_patch(current: ConversionOptions, data: dict[str, Any]) -> ConversionOptions:
    """Update ConversionOptions from a partial frontend JSON payload."""
    output_mode = data.get("outputMode", current.output_mode)
    if output_mode not in ("alongside", "directory"):
        output_mode = current.output_mode

    output_dir_raw = data.get("outputDir", str(current.output_dir) if current.output_dir else "")
    output_dir = Path(output_dir_raw) if output_dir_raw else None

    collision = data.get("collisionPolicy", current.collision_policy)
    if isinstance(collision, str):
        collision_lower = collision.lower()
        if collision_lower in ("rename", "overwrite", "skip"):
            collision = collision_lower
        else:
            collision = current.collision_policy
    else:
        collision = current.collision_policy

    raw_rules = data.get("rules")
    if isinstance(raw_rules, list) and all(isinstance(r, str) for r in raw_rules):
        rules = tuple(raw_rules)
    else:
        rules = current.rules

    exif_raw = data.get("exiftoolPath", current.exiftool_path or "")
    exif_path = exif_raw.strip() if isinstance(exif_raw, str) and exif_raw.strip() else None

    return ConversionOptions(
        output_mode=output_mode,  # type: ignore[arg-type]
        output_dir=output_dir,
        preserve_structure=bool(data.get("preserveStructure", current.preserve_structure)),
        collision_policy=collision,  # type: ignore[arg-type]
        enable_plugins=bool(data.get("enablePlugins", current.enable_plugins)),
        enhanced_pdf=bool(data.get("enhancedPdf", current.enhanced_pdf)),
        offline_ocr=bool(data.get("offlineOcr", current.offline_ocr)),
        clean_html=bool(data.get("cleanHtml", current.clean_html)),
        rules=rules,
        exiftool_path=exif_path,
        auto_save=bool(data.get("autoSave", current.auto_save)),
        compact_for_ai=bool(data.get("compactForAi", current.compact_for_ai)),
    )


class DesktopBridgeCallbacks:
    """Callbacks invoked by the HTTP server to interact with Qt dialogs / settings."""

    def __init__(
        self,
        *,
        get_options: Callable[[], ConversionOptions],
        set_options: Callable[[ConversionOptions], None],
        pick_files: Callable[[], list[Path]],
        pick_folder: Callable[[], Optional[Path]],
        pick_output_folder: Callable[[], Optional[Path]],
        pick_save_file: Callable[[str, str], Optional[Path]],
        open_path: Callable[[Path], None],
    ) -> None:
        self.get_options = get_options
        self.set_options = set_options
        self.pick_files = pick_files
        self.pick_folder = pick_folder
        self.pick_output_folder = pick_output_folder
        self.pick_save_file = pick_save_file
        self.open_path = open_path


class LocalStudioServer:
    """Embedded localhost HTTP server serving the static v0 UI and conversion API."""

    def __init__(
        self,
        *,
        service: MarkItDownService,
        callbacks: DesktopBridgeCallbacks,
        web_dist_dir: Optional[Path] = None,
    ) -> None:
        self.service = service
        self.callbacks = callbacks
        self.web_dist_dir = web_dist_dir or resolve_web_dist_dir()
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def port(self) -> int:
        if self._httpd is None:
            raise RuntimeError("Server not started")
        return int(self._httpd.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> str:
        server_ref = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, status: int, payload: Any) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _read_json_body(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0:
                    return {}
                raw = self.rfile.read(length)
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}

            def _serve_static(self, raw_path: str) -> None:
                clean_path = urllib.parse.unquote(raw_path.split("?", 1)[0]).lstrip("/")
                dist_root = server_ref.web_dist_dir.resolve()
                if not dist_root.exists():
                    self._send_json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        {"error": f"Web bundle missing at {dist_root}"},
                    )
                    return

                candidate = (dist_root / clean_path).resolve()
                if not str(candidate).startswith(str(dist_root)):
                    self.send_error(HTTPStatus.FORBIDDEN)
                    return

                if candidate.is_dir():
                    candidate = candidate / "index.html"
                elif not candidate.exists():
                    html_fallback = (dist_root / f"{clean_path}.html").resolve()
                    if html_fallback.exists():
                        candidate = html_fallback
                    else:
                        candidate = dist_root / "index.html"

                if not candidate.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return

                mime_type, _ = mimetypes.guess_type(str(candidate))
                data = candidate.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime_type or "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                path = self.path.split("?", 1)[0]
                if path == "/api/health":
                    self._send_json(
                        HTTPStatus.OK,
                        {"ok": True, "version": __version__, "mode": "desktop"},
                    )
                    return
                if path == "/api/settings":
                    opts = server_ref.callbacks.get_options()
                    self._send_json(HTTPStatus.OK, serialize_options(opts))
                    return
                self._serve_static(self.path)

            def do_POST(self) -> None:  # noqa: N802
                path = self.path.split("?", 1)[0]
                try:
                    if path == "/api/settings":
                        payload = self._read_json_body()
                        updated = apply_options_patch(
                            server_ref.callbacks.get_options(), payload
                        )
                        server_ref.callbacks.set_options(updated)
                        self._send_json(HTTPStatus.OK, serialize_options(updated))
                        return

                    if path == "/api/pick-files":
                        paths = server_ref.callbacks.pick_files()
                        expanded = collect_input_files(paths)
                        self._send_json(
                            HTTPStatus.OK,
                            {"items": [serialize_local_item(p, r) for p, r in expanded]},
                        )
                        return

                    if path == "/api/pick-folder":
                        folder = server_ref.callbacks.pick_folder()
                        expanded = collect_input_files([folder]) if folder else []
                        self._send_json(
                            HTTPStatus.OK,
                            {"items": [serialize_local_item(p, r) for p, r in expanded]},
                        )
                        return

                    if path == "/api/pick-output-folder":
                        folder = server_ref.callbacks.pick_output_folder()
                        if folder is not None:
                            opts = server_ref.callbacks.get_options()
                            updated = ConversionOptions(
                                output_mode="directory",
                                output_dir=folder,
                                preserve_structure=opts.preserve_structure,
                                collision_policy=opts.collision_policy,
                                enable_plugins=opts.enable_plugins,
                                enhanced_pdf=opts.enhanced_pdf,
                                offline_ocr=opts.offline_ocr,
                                clean_html=opts.clean_html,
                                rules=opts.rules,
                                exiftool_path=opts.exiftool_path,
                                auto_save=opts.auto_save,
                                compact_for_ai=opts.compact_for_ai,
                            )
                            server_ref.callbacks.set_options(updated)
                        self._send_json(
                            HTTPStatus.OK,
                            {"outputDir": str(folder) if folder else ""},
                        )
                        return

                    if path == "/api/expand-paths":
                        payload = self._read_json_body()
                        raw_paths = payload.get("paths") or []
                        expanded = collect_input_files(
                            [Path(p) for p in raw_paths if isinstance(p, str)]
                        )
                        self._send_json(
                            HTTPStatus.OK,
                            {"items": [serialize_local_item(p, r) for p, r in expanded]},
                        )
                        return

                    if path == "/api/convert":
                        payload = self._read_json_body()
                        source = str(payload.get("source") or "").strip()
                        root_raw = payload.get("rootDir")
                        root_dir = Path(root_raw) if isinstance(root_raw, str) and root_raw else None
                        opts = server_ref.callbacks.get_options()
                        if isinstance(payload.get("options"), dict):
                            opts = apply_options_patch(opts, payload["options"])

                        res = server_ref.service.convert_item(
                            source,
                            root_dir=root_dir,
                            options=opts,
                        )
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "status": res.status,
                                "markdown": res.markdown,
                                "title": res.title,
                                "outputPath": str(res.output_path) if res.output_path else None,
                                "warning": res.warning,
                                "error": res.error,
                                "durationMs": res.duration_ms,
                                "isUrl": is_url(source),
                            },
                        )
                        return

                    if path == "/api/convert-upload":
                        length = int(self.headers.get("Content-Length", "0") or "0")
                        if length <= 0:
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"status": "error", "error": "Empty upload body."},
                            )
                            return
                        raw_name = urllib.parse.unquote(
                            self.headers.get("X-Filename", "uploaded.bin")
                        )
                        safe_name = Path(raw_name).name or "uploaded.bin"
                        file_bytes = self.rfile.read(length)
                        opts = server_ref.callbacks.get_options()
                        # Uploaded browser blobs don't carry a source directory path,
                        # so auto-save only when an explicit output_dir is configured.
                        upload_opts = ConversionOptions(
                            output_mode=opts.output_mode,
                            output_dir=opts.output_dir,
                            preserve_structure=False,
                            collision_policy=opts.collision_policy,
                            enable_plugins=opts.enable_plugins,
                            enhanced_pdf=opts.enhanced_pdf,
                            offline_ocr=opts.offline_ocr,
                            clean_html=opts.clean_html,
                            rules=opts.rules,
                            exiftool_path=opts.exiftool_path,
                            auto_save=bool(opts.auto_save and opts.output_mode == "directory" and opts.output_dir),
                            compact_for_ai=opts.compact_for_ai,
                        )
                        with tempfile.TemporaryDirectory() as tmp_dir:
                            tmp_file = Path(tmp_dir) / safe_name
                            tmp_file.write_bytes(file_bytes)
                            res = server_ref.service.convert_item(
                                str(tmp_file),
                                options=upload_opts,
                            )
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "status": res.status,
                                "markdown": res.markdown,
                                "title": res.title,
                                "outputPath": str(res.output_path) if res.output_path else None,
                                "warning": res.warning,
                                "error": res.error,
                                "durationMs": res.duration_ms,
                                "isUrl": False,
                            },
                        )
                        return

                    if path == "/api/combine":
                        payload = self._read_json_body()
                        raw_items = payload.get("items") or []
                        opts = server_ref.callbacks.get_options()
                        compact = bool(payload.get("compactForAi", opts.compact_for_ai))
                        combined = combine_markdown_documents(
                            raw_items if isinstance(raw_items, list) else [],
                            compact_for_ai=compact,
                        )
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "markdown": combined.markdown,
                                "docCount": combined.doc_count,
                                "rawChars": combined.raw_chars,
                                "compactChars": combined.compact_chars,
                                "rawTokensEst": combined.raw_tokens_est,
                                "compactTokensEst": combined.compact_tokens_est,
                                "savedPercent": combined.saved_percent,
                            },
                        )
                        return

                    if path == "/api/export-separate":
                        payload = self._read_json_body()
                        raw_items = payload.get("items") or []
                        if not isinstance(raw_items, list) or not raw_items:
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"error": "No converted items provided to export."},
                            )
                            return

                        target_dir = server_ref.callbacks.pick_output_folder()
                        if target_dir is None:
                            self._send_json(
                                HTTPStatus.OK,
                                {"cancelled": True, "savedCount": 0, "skippedCount": 0, "outputDir": "", "paths": []},
                            )
                            return

                        opts = server_ref.callbacks.get_options()
                        export_opts = ConversionOptions(
                            output_mode="directory",
                            output_dir=target_dir,
                            preserve_structure=opts.preserve_structure,
                            collision_policy=opts.collision_policy,
                            enable_plugins=opts.enable_plugins,
                            enhanced_pdf=opts.enhanced_pdf,
                            offline_ocr=opts.offline_ocr,
                            clean_html=opts.clean_html,
                            rules=opts.rules,
                            exiftool_path=opts.exiftool_path,
                            auto_save=True,
                            compact_for_ai=opts.compact_for_ai,
                        )
                        saved_paths: list[str] = []
                        saved_by_id: dict[str, str] = {}
                        skipped_count = 0

                        for entry in raw_items:
                            if not isinstance(entry, dict):
                                continue
                            md_text = str(entry.get("markdown") or "")
                            if not md_text.strip():
                                continue
                            entry_id = str(entry.get("id") or "")
                            src = str(entry.get("source") or "").strip()
                            name = str(entry.get("name") or "document").strip()
                            root_raw = entry.get("rootDir")
                            root_dir = Path(root_raw) if isinstance(root_raw, str) and root_raw else None

                            planned = (
                                resolve_output_path(src, root_dir, export_opts)
                                if src
                                else None
                            )
                            if planned is None:
                                stem = sanitize_filename(Path(name).stem or name, fallback="document")
                                planned = target_dir / f"{stem}.md"

                            dest_path, should_skip = apply_collision_policy(
                                planned, export_opts.collision_policy
                            )
                            if should_skip or dest_path is None:
                                skipped_count += 1
                                continue

                            dest_path.parent.mkdir(parents=True, exist_ok=True)
                            dest_path.write_text(md_text, encoding="utf-8")
                            saved_paths.append(str(dest_path))
                            if entry_id:
                                saved_by_id[entry_id] = str(dest_path)

                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "cancelled": False,
                                "savedCount": len(saved_paths),
                                "skippedCount": skipped_count,
                                "outputDir": str(target_dir),
                                "paths": saved_paths,
                                "pathsById": saved_by_id,
                            },
                        )
                        return

                    if path == "/api/save-as":
                        payload = self._read_json_body()
                        suggested = str(payload.get("suggestedName") or "document.md")
                        markdown = str(payload.get("markdown") or "")
                        target = server_ref.callbacks.pick_save_file(suggested, markdown)
                        if target is not None:
                            target.write_text(markdown, encoding="utf-8")
                        self._send_json(
                            HTTPStatus.OK,
                            {"savedPath": str(target) if target else ""},
                        )
                        return

                    if path == "/api/open-path":
                        payload = self._read_json_body()
                        target_raw = str(payload.get("path") or "").strip()
                        if target_raw:
                            server_ref.callbacks.open_path(Path(target_raw))
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return

                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})
                except Exception as exc:
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"status": "error", "error": f"{type(exc).__name__}: {exc}"},
                    )

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="MarkItDownLocalServer",
            daemon=True,
        )
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
