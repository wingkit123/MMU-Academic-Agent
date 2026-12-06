"""On-demand read-only MMU CLIC sync (Class Schedule, Attendance, Exam Timetable) via ego-browser."""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .account_identity import load_pin
from .clic_parser import (
    CLIC_HOME_URL,
    CLIC_URLS,
    is_clic_session_expired,
    parse_attendance,
    parse_class_schedule,
    parse_exam_timetable,
)
from .clic_store import save_clic_cache
from .client import MoodleError
from .snapshot_backend import _require_local_opt_in

_SCRIPT = Path(__file__).with_name("ego_clic_sync.mjs")


def _extract_json_line(stdout):
    for line in reversed((stdout or "").splitlines()):
        stripped = line.strip()
        if stripped.startswith("MMU_CLIC_RESULT:"):
            try:
                return json.loads(stripped[len("MMU_CLIC_RESULT:"):])
            except json.JSONDecodeError:
                continue
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                continue
    raise MoodleError("clic_sync_invalid_output", "CLIC sync script did not return a valid JSON payload.")


def _run_ego_clic(*, space_id=None, space_name=None, timeout=90):
    exe = shutil.which("ego-browser")
    if not exe:
        raise MoodleError("ego_unavailable", "ego-browser CLI was not found on PATH.")
    cfg = {
        "spaceId": space_id,
        "spaceName": space_name,
        "homeUrl": CLIC_HOME_URL,
        "urls": CLIC_URLS,
    }
    script_url = _SCRIPT.resolve().as_uri()
    wrapper_src = f"globalThis.__MMU_CLIC_CFG__ = {json.dumps(cfg)};\nawait import({json.dumps(script_url)});\n"
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", encoding="utf-8", delete=False) as tf:
        tf.write(wrapper_src)
        wrapper_path = tf.name
    try:
        wrapper_url = Path(wrapper_path).resolve().as_uri()
        entry = f"await import('{wrapper_url}')"
        proc = subprocess.run(
            [exe, "nodejs", "-e", entry],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    finally:
        try:
            os.unlink(wrapper_path)
        except OSError:
            pass
    if proc.returncode != 0:
        raise MoodleError("clic_sync_failed", (proc.stderr or proc.stdout or "ego-browser failed").strip()[:400])
    combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
    return _extract_json_line(combined)


def sync_clic(*, space_id=None, space_name=None, dry_run=False, now=None):
    _require_local_opt_in()
    pin = load_pin()
    now = int(time.time()) if now is None else now
    if space_id is None and not space_name:
        env_id = os.getenv("MMU_EGO_SPACE_ID")
        space_id = int(env_id) if env_id and env_id.isdigit() else None
        space_name = os.getenv("MMU_EGO_SPACE_NAME") or "MMU Academic"

    raw = _run_ego_clic(space_id=space_id, space_name=space_name)
    if raw.get("status") == "session_expired":
        raise MoodleError("clic_session_expired", "CLIC session has expired (cmd=expire). Please log in again in ego-browser and retry.")
    if raw.get("status") != "ok":
        raise MoodleError(raw.get("status", "clic_sync_failed"), "CLIC tab or space was not ready in ego-browser.")

    att_raw = raw.get("attendance") or {}
    sch_raw = raw.get("class_schedule") or {}
    exm_raw = raw.get("examinations") or {}

    for section_name, section in (("attendance", att_raw), ("class_schedule", sch_raw), ("examinations", exm_raw)):
        if is_clic_session_expired(section.get("url", ""), section.get("body_text", "")):
            raise MoodleError("clic_session_expired", f"CLIC session expired while reading {section_name}. Please log in again.")

    payload = {
        "version": 1,
        "synced_at": now,
        "attendance": parse_attendance(
            att_raw.get("headers", []),
            att_raw.get("rows", []),
            body_text=att_raw.get("body_text", ""),
            source_url=att_raw.get("url") or CLIC_URLS["attendance"],
        ),
        "class_schedule": parse_class_schedule(
            sch_raw.get("body_text", ""),
            source_url=sch_raw.get("url") or CLIC_URLS["class_schedule"],
        ),
        "exam_timetable": parse_exam_timetable(
            exm_raw.get("headers", []),
            exm_raw.get("rows", []),
            body_text=exm_raw.get("body_text", ""),
            source_url=exm_raw.get("url") or CLIC_URLS["examinations"],
        ),
    }

    if not dry_run:
        save_clic_cache(pin, payload)

    return {
        "status": "dry_run" if dry_run else "ok",
        "synced_at": now,
        "attendance_count": len(payload["attendance"]["records"]),
        "at_risk_count": payload["attendance"]["at_risk_count"],
        "class_schedule_count": len(payload["class_schedule"]["records"]),
        "exam_timetable_status": payload["exam_timetable"]["status"],
        "exam_timetable_count": len(payload["exam_timetable"]["records"]),
        "payload": payload,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sync",))
    parser.add_argument("--space-id", type=int, default=None)
    parser.add_argument("--space-name", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--local-content", action="store_true")
    args = parser.parse_args()
    try:
        res = sync_clic(space_id=args.space_id, space_name=args.space_name, dry_run=args.dry_run)
        if not args.local_content:
            res = {k: v for k, v in res.items() if k != "payload"}
        print(json.dumps(res, ensure_ascii=False))
    except MoodleError as exc:
        print(json.dumps({"status": "unavailable", "error": exc.code, "message": exc.message}, ensure_ascii=False))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
