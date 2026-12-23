"""Ultra-lightweight silent local receiver for MMU Silent Sync browser extension.

Listens ONLY on 127.0.0.1:18765 and atomically writes read-only snapshots
pushed by the local Chrome/Edge extension into data/snapshot.json.

Run silently with zero console window:
    pythonw.exe receiver.py
"""

from __future__ import annotations

import datetime as dt
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
from typing import Any

import config
from report_generator import write_markdown_report


def _setup_logging() -> logging.Logger:
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("mmu_receiver")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            config.LOG_PATH,
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    return logger


LOGGER = _setup_logging()


def _load_token() -> str:
    if not config.TOKEN_PATH.exists():
        return ""
    return config.TOKEN_PATH.read_text(encoding="utf-8-sig").strip()


def _read_snapshot() -> dict[str, Any]:
    if not config.SNAPSHOT_PATH.exists():
        return {}
    try:
        return json.loads(config.SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _merge_snapshot(source: str, payload: dict[str, Any]) -> dict[str, Any]:
    now_iso = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    snap = _read_snapshot()
    snap["last_updated"] = now_iso

    if source == "ebwise":
        snap["ebwise"] = {
            "status": payload.get("status", "ok"),
            "last_synced": now_iso,
            "assignments": payload.get("assignments", []),
            "announcements": payload.get("announcements", []),
            "courses": payload.get("courses", []),
        }
    elif source == "clic":
        prev_clic = snap.get("clic") or {}
        section = payload.get("section", "all")
        clic_out = {
            "status": payload.get("status", "ok"),
            "last_synced": now_iso,
            "schedule": prev_clic.get("schedule", {}),
            "attendance": prev_clic.get("attendance", {}),
        }
        if section in ("all", "schedule") and payload.get("schedule"):
            clic_out["schedule"] = payload["schedule"]
        if section in ("all", "attendance") and payload.get("attendance"):
            clic_out["attendance"] = payload["attendance"]
        snap["clic"] = clic_out

    eb_ok = (snap.get("ebwise") or {}).get("status") == "ok"
    cl_ok = (snap.get("clic") or {}).get("status") == "ok"
    snap["overall_status"] = "ok" if (eb_ok and cl_ok) else ("partial" if (eb_ok or cl_ok) else "pending")

    _write_json_atomic(config.SNAPSHOT_PATH, snap)
    try:
        write_markdown_report(snap, config.REPORT_PATH)
    except Exception as exc:
        LOGGER.warning("Failed to write report.md: %s", exc)
    return snap


class SyncHandler(BaseHTTPRequestHandler):
    server_version = "MMUSilentSync/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress default stderr logging (safe under pythonw.exe)
        return

    def _send_json(self, code: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        origin = self.headers.get("Origin", "")
        if origin.startswith(("chrome-extension://", "extension://")):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-MMU-Token")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        expected = _load_token()
        provided = (self.headers.get("X-MMU-Token") or "").strip()
        if not expected or not provided:
            return False
        return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))

    def do_OPTIONS(self) -> None:
        self._send_json(200, {"ok": True})

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "snapshot_exists": config.SNAPSHOT_PATH.exists()})
            return
        if self.path == "/snapshot":
            if not self._authorized():
                self._send_json(403, {"error": "unauthorized"})
                return
            self._send_json(200, _read_snapshot())
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/sync":
            self._send_json(404, {"error": "not_found"})
            return
        if not self._authorized():
            LOGGER.warning("Rejected unauthorized POST /sync request.")
            self._send_json(403, {"error": "unauthorized"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 5 * 1024 * 1024:
                self._send_json(400, {"error": "invalid_content_length"})
                return
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            LOGGER.warning("Invalid JSON payload: %s", exc)
            self._send_json(400, {"error": "invalid_json"})
            return

        source = data.get("source")
        payload = data.get("payload")
        if source not in ("ebwise", "clic") or not isinstance(payload, dict):
            self._send_json(400, {"error": "invalid_source_or_payload"})
            return

        snap = _merge_snapshot(source, payload)
        LOGGER.info(
            "Updated snapshot from %s (overall_status=%s, ebwise_assignments=%d, ebwise_announcements=%d)",
            source,
            snap.get("overall_status"),
            len((snap.get("ebwise") or {}).get("assignments") or []),
            len((snap.get("ebwise") or {}).get("announcements") or []),
        )
        self._send_json(200, {"status": "ok", "last_updated": snap.get("last_updated")})


def main() -> int:
    try:
        server = ThreadingHTTPServer((config.HOST, config.PORT), SyncHandler)
    except OSError as exc:
        LOGGER.error("Cannot bind %s:%d (already running?): %s", config.HOST, config.PORT, exc)
        return 1
    LOGGER.info("MMU Silent Sync receiver listening on http://%s:%d", config.HOST, config.PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        LOGGER.info("MMU Silent Sync receiver stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
