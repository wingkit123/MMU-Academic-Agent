"""On-demand read-only MMU Outlook Web sync via Chrome/Edge CDP or Ego Browser."""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .account_identity import load_pin
from .browser_runtime import node_executable, resolve_browser_backend, resolve_cdp_url, validate_cdp_url
from .local_fs import emit, failure
from .client import MoodleError
from .ego_runtime import is_module_enabled
from .outlook_parser import (
    OUTLOOK_ALLOWED_ORIGINS,
    is_outlook_session_expired,
    normalize_outlook_messages,
)
from .outlook_store import load_outlook_cache, save_outlook_cache
from .snapshot_backend import _require_local_opt_in

_SCRIPT = Path(__file__).with_name("outlook_sync.mjs")


def _extract_json_line(stdout):
    for line in reversed((stdout or "").splitlines()):
        stripped = line.strip()
        if stripped.startswith("MMU_OUTLOOK_RESULT:"):
            try:
                return json.loads(stripped[len("MMU_OUTLOOK_RESULT:"):])
            except json.JSONDecodeError:
                continue
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                continue
    raise MoodleError("outlook_sync_invalid_output", "Outlook sync script did not return a valid JSON payload.")


def _run_outlook_browser(*, max_messages=30, space_id=None, space_name=None, browser_backend=None, cdp_url=None, timeout=60):
    selected_backend = browser_backend or resolve_browser_backend(default_when_unset="cdp")
    if selected_backend not in {"cdp", "ego"}:
        raise MoodleError("invalid_configuration", "Browser backend must be 'cdp' or 'ego'.")
    if selected_backend == "cdp":
        endpoint = validate_cdp_url(cdp_url) if cdp_url is not None else resolve_cdp_url()
        exe = node_executable()
        cfg = {
            "browserBackend": "cdp",
            "cdpUrl": endpoint,
            "cdpAdapterUri": Path(__file__).with_name("browser_cdp.mjs").resolve().as_uri(),
            "allowedOrigins": list(OUTLOOK_ALLOWED_ORIGINS),
            "maxMessages": max_messages,
        }
    else:
        exe = shutil.which("ego-browser")
        if not exe:
            raise MoodleError("ego_unavailable", "ego-browser CLI was not found on PATH.")
        cfg = {
            "browserBackend": "ego",
            "spaceId": space_id,
            "spaceName": space_name,
            "allowedOrigins": list(OUTLOOK_ALLOWED_ORIGINS),
            "maxMessages": max_messages,
        }
    script_url = _SCRIPT.resolve().as_uri()
    wrapper_src = f"globalThis.__MMU_OUTLOOK_CFG__ = {json.dumps(cfg)};\nawait import({json.dumps(script_url)});\n"
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", encoding="utf-8", delete=False) as tf:
        tf.write(wrapper_src)
        wrapper_path = tf.name
    try:
        if selected_backend == "cdp":
            cmd = [exe, wrapper_path]
        else:
            wrapper_url = Path(wrapper_path).resolve().as_uri()
            cmd = [exe, "nodejs", "-e", f"await import('{wrapper_url}')"]
        proc = subprocess.run(
            cmd,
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
        raise MoodleError("outlook_sync_failed", (proc.stderr or proc.stdout or f"{selected_backend} browser runner failed").strip()[:400])
    combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
    return _extract_json_line(combined)


def sync_outlook(*, max_messages=30, space_id=None, space_name=None, browser_backend=None, cdp_url=None, dry_run=False, now=None):
    if type(max_messages) is not int or not 1 <= max_messages <= 100:
        raise MoodleError("invalid_arguments", "max_messages must be between 1 and 100.")
    _require_local_opt_in()
    if not is_module_enabled("outlook"):
        raise MoodleError("module_disabled", "Outlook is disabled in preferences. Re-enable it first with: .\\mmu.cmd configure")
    pin = load_pin()
    now_epoch = int(time.time()) if now is None else int(now)
    selected_backend = browser_backend or resolve_browser_backend(default_when_unset="cdp")
    if selected_backend == "ego" and space_id is None and not space_name:
        env_id = os.getenv("MMU_EGO_SPACE_ID")
        space_id = int(env_id) if env_id and env_id.isdigit() else None
        space_name = os.getenv("MMU_EGO_SPACE_NAME") or "MMU Academic"

    raw = _run_outlook_browser(
        max_messages=max_messages,
        space_id=space_id,
        space_name=space_name,
        browser_backend=selected_backend,
        cdp_url=cdp_url,
    )
    status = raw.get("status")
    if status == "outlook_login_required" or (status == "ok" and is_outlook_session_expired(raw)):
        raise MoodleError("outlook_login_required", "Outlook Web session requires login in the dedicated browser window.")
    if status != "ok":
        err_code = status or "outlook_sync_failed"
        messages_by_code = {
            "outlook_tab_not_found": "No Outlook Web tab found in the dedicated browser. Launch with -IncludeOutlook or open https://outlook.office.com/mail/.",
            "ambiguous_page": "Multiple Outlook Web tabs are open; keep exactly one Outlook tab open.",
            "cdp_unavailable": "Cannot connect to local Chrome/Edge CDP endpoint. Run start-browser first.",
            "browser_dependency_missing": "playwright-core is missing. Run 'npm.cmd install --omit=dev'.",
            "user_control": "Ego Space is currently under manual user control.",
        }
        raise MoodleError(err_code, messages_by_code.get(err_code, f"Outlook sync failed ({err_code})."))

    messages = normalize_outlook_messages(raw.get("messages") or [], max_messages=max_messages)
    previous = None
    if not dry_run:
        try:
            previous = load_outlook_cache(pin, now=now_epoch)
        except (OSError, ValueError):
            pass
    mailbox_origin = raw.get("origin") or "https://outlook.office.com"
    payload = {
        "synced_at": now_epoch,
        "mailbox_origin": mailbox_origin,
        "messages": messages,
    }
    if not dry_run:
        try:
            save_outlook_cache(pin, payload)
        except ValueError as exc:
            raise MoodleError(str(exc) or "outlook_cache_invalid", "Could not persist encrypted Outlook snapshot.") from None

    academic_count = sum(1 for m in messages if m.get("is_academic"))
    unread_count = sum(1 for m in messages if not m.get("is_read", True))
    summary = {
        "status": "dry_run" if dry_run else "ok",
        "browser_backend": raw.get("browser_backend", selected_backend),
        "mailbox_origin": mailbox_origin,
        "synced_at": now_epoch,
        "messages_count": len(messages),
        "unread_count": unread_count,
        "academic_count": academic_count,
        "new_academic_count": (sum(1 for m in messages if m.get("is_academic") and m.get("message_id") not in
                                   {old.get("message_id") for old in previous["messages"]}) if previous is not None else 0),
    }
    if dry_run:
        summary["messages"] = messages
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="sync", choices=("sync",))
    parser.add_argument("--max-messages", type=int, default=30)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--local-content", action="store_true")
    parser.add_argument("--browser", choices=("cdp", "ego"), default=None)
    parser.add_argument("--cdp-url", default=None)
    args = parser.parse_args(argv)
    try:
        res = sync_outlook(
            max_messages=args.max_messages,
            browser_backend=args.browser,
            cdp_url=args.cdp_url,
            dry_run=args.dry_run,
        )
        emit(res)
        return 0
    except (MoodleError, OSError, ValueError) as exc:
        emit(failure(exc, step="outlook-sync"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
