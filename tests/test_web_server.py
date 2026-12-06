"""Integration tests for LocalStudioServer and WebStudioWindow."""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from markitdown_app.converter import ConversionOptions, MarkItDownService
from markitdown_app.web_server import DesktopBridgeCallbacks, LocalStudioServer, resolve_web_dist_dir


def _http_json(url: str, *, method: str = "GET", body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def test_local_studio_server_end_to_end(tmp_path: Path) -> None:
    sample_csv = tmp_path / "metrics.csv"
    sample_csv.write_text("quarter,revenue\nQ1,124000\n", encoding="utf-8")

    state = {"opts": ConversionOptions(output_mode="alongside", auto_save=True)}
    callbacks = DesktopBridgeCallbacks(
        get_options=lambda: state["opts"],
        set_options=lambda o: state.__setitem__("opts", o),
        pick_files=lambda: [sample_csv],
        pick_folder=lambda: None,
        pick_output_folder=lambda: tmp_path,
        pick_save_file=lambda name, _md: tmp_path / name,
        open_path=lambda _p: None,
    )

    server = LocalStudioServer(
        service=MarkItDownService(),
        callbacks=callbacks,
        web_dist_dir=resolve_web_dist_dir(),
    )
    base_url = server.start()
    try:
        # Static index.html serves cleanly
        with urllib.request.urlopen(base_url + "/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            assert resp.status == 200
            assert "MarkItDown Studio" in html

        # Health & settings roundtrip
        health = _http_json(base_url + "/api/health")
        assert health["ok"] is True

        updated = _http_json(
            base_url + "/api/settings",
            method="POST",
            body={
                "rules": ["Default MarkItDown", "PDF Layout Engine", "Offline OCR", "Clean HTML"],
                "collisionPolicy": "overwrite",
            },
        )
        assert updated["rules"][0] == "Default MarkItDown"
        assert updated["collisionPolicy"] == "overwrite"

        # Convert local file via /api/convert
        conv = _http_json(
            base_url + "/api/convert",
            method="POST",
            body={"source": str(sample_csv), "rootDir": None},
        )
        assert conv["status"] == "done"
        assert "124000" in conv["markdown"]
        assert (tmp_path / "metrics.md").exists()

        # Convert uploaded file bytes via /api/convert-upload
        req = urllib.request.Request(
            base_url + "/api/convert-upload",
            data=b"<h1>Uploaded Title</h1><p>Body text.</p>",
            headers={"X-Filename": "note.html"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            up_res = json.loads(resp.read().decode("utf-8"))
        assert up_res["status"] == "done"
        assert "Uploaded Title" in up_res["markdown"]

        # Combine into one master Markdown via /api/combine
        combined = _http_json(
            base_url + "/api/combine",
            method="POST",
            body={
                "items": [
                    {"name": "metrics.csv", "markdown": conv["markdown"]},
                    {"name": "note.html", "markdown": up_res["markdown"]},
                ],
                "compactForAi": True,
            },
        )
        assert combined["docCount"] == 2
        assert "## [1] metrics.csv" in combined["markdown"]
        assert "## [2] note.html" in combined["markdown"]
        assert combined["compactTokensEst"] > 0

        # Export separate .md files via /api/export-separate
        export_dir = tmp_path / "exported_sep"
        export_dir.mkdir()
        callbacks.pick_output_folder = lambda: export_dir
        sep = _http_json(
            base_url + "/api/export-separate",
            method="POST",
            body={
                "items": [
                    {"id": "1", "name": "metrics.csv", "source": str(sample_csv), "markdown": conv["markdown"]},
                    {"id": "2", "name": "note.html", "source": "", "markdown": up_res["markdown"]},
                ]
            },
        )
        assert sep["savedCount"] == 2
        assert (export_dir / "metrics.md").exists()
        assert (export_dir / "note.md").exists()
        assert sep["pathsById"]["1"].endswith("metrics.md")
    finally:
        server.stop()
