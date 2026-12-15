"""On-demand read-only MMU Microsoft Teams Web sync via Chrome/Edge CDP or Ego Browser."""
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
from .client import MoodleError
from .ego_runtime import is_module_enabled
from .local_fs import emit, failure
from .snapshot_backend import _require_local_opt_in
from .teams_parser import (
    TEAMS_ALLOWED_ORIGINS,
    is_teams_session_expired,
    merge_teams_items,
    normalize_teams_items,
)
from .teams_store import load_teams_cache, save_teams_cache

_SCRIPT = Path(__file__).with_name("teams_sync.mjs")


def _extract_json_line(stdout):
    for line in reversed((stdout or "").splitlines()):
        stripped = line.strip()
        if stripped.startswith("MMU_TEAMS_RESULT:"):
            try:
                return json.loads(stripped[len("MMU_TEAMS_RESULT:"):])
            except json.JSONDecodeError:
                continue
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                continue
    raise MoodleError("teams_sync_invalid_output", "Teams sync script did not return a valid JSON payload.")


def _run_teams_browser(*, max_items=30, space_id=None, space_name=None, browser_backend=None, cdp_url=None, timeout=60):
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
            "allowedOrigins": list(TEAMS_ALLOWED_ORIGINS),
            "maxItems": max_items,
        }
    else:
        exe = shutil.which("ego-browser")
        if not exe:
            raise MoodleError("ego_unavailable", "ego-browser CLI was not found on PATH.")
        cfg = {
            "browserBackend": "ego",
            "spaceId": space_id,
            "spaceName": space_name,
            "allowedOrigins": list(TEAMS_ALLOWED_ORIGINS),
            "maxItems": max_items,
        }
    script_url = _SCRIPT.resolve().as_uri()
    wrapper_src = f"globalThis.__MMU_TEAMS_CFG__ = {json.dumps(cfg)};\nawait import({json.dumps(script_url)});\n"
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
        raise MoodleError("teams_sync_failed", (proc.stderr or proc.stdout or f"{selected_backend} browser runner failed").strip()[:400])
    combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
    return _extract_json_line(combined)


def sync_teams(*, max_items=30, space_id=None, space_name=None, browser_backend=None, cdp_url=None, dry_run=False, now=None):
    if type(max_items) is not int or not 1 <= max_items <= 100:
        raise MoodleError("invalid_arguments", "max_items must be between 1 and 100.")
    _require_local_opt_in()
    if not is_module_enabled("teams"):
        raise MoodleError("module_disabled", "Microsoft Teams is disabled in preferences. Re-enable it first with: .\\mmu.cmd configure")
    pin = load_pin()
    now_epoch = int(time.time()) if now is None else int(now)
    selected_backend = browser_backend or resolve_browser_backend(default_when_unset="cdp")
    if selected_backend == "ego" and space_id is None and not space_name:
        env_id = os.getenv("MMU_EGO_SPACE_ID")
        space_id = int(env_id) if env_id and env_id.isdigit() else None
        space_name = os.getenv("MMU_EGO_SPACE_NAME") or "MMU Academic"

    raw = _run_teams_browser(
        max_items=max_items,
        space_id=space_id,
        space_name=space_name,
        browser_backend=selected_backend,
        cdp_url=cdp_url,
    )
    status = raw.get("status")
    if status == "teams_login_required" or (status == "ok" and is_teams_session_expired(raw)):
        raise MoodleError("teams_login_required", "Microsoft Teams Web session requires login in the dedicated browser window.")
    if status != "ok":
        err_code = status or "teams_sync_failed"
        messages_by_code = {
            "teams_tab_not_found": "No Microsoft Teams Web tab found in the dedicated browser. Launch with -IncludeTeams or open https://teams.cloud.microsoft/.",
            "teams_private_chat_excluded": "Private Teams chats are excluded. Open a course Team channel, Assignments, or Calendar view in Teams Web.",
            "ambiguous_page": "Multiple Microsoft Teams Web tabs are open; keep exactly one Teams tab open.",
            "cdp_unavailable": "Cannot connect to local Chrome/Edge CDP endpoint. Run start-browser first.",
            "browser_dependency_missing": "playwright-core is missing. Run 'npm.cmd install --omit=dev'.",
            "user_control": "Ego Space is currently under manual user control.",
        }
        raise MoodleError(err_code, messages_by_code.get(err_code, f"Teams sync failed ({err_code})."))

    items = normalize_teams_items(raw.get("items") or [], max_items=max_items)
    previous = None
    if not dry_run:
        try:
            previous = load_teams_cache(pin, now=now_epoch)
        except (OSError, ValueError):
            pass
    teams_origin = raw.get("origin") or "https://teams.cloud.microsoft"
    previous_items = previous.get("items") if isinstance(previous, dict) else []
    merged_items = merge_teams_items(previous_items, items, max_items=max(150, max_items))
    payload = {
        "synced_at": now_epoch,
        "teams_origin": teams_origin,
        "items": merged_items,
    }
    if not dry_run:
        try:
            save_teams_cache(pin, payload)
        except ValueError as exc:
            raise MoodleError(str(exc) or "teams_cache_invalid", "Could not persist encrypted Teams snapshot.") from None

    academic_count = sum(1 for item in items if item.get("is_academic"))
    channel_posts_count = sum(1 for item in items if item.get("kind") == "channel_post")
    assignments_count = sum(1 for item in items if item.get("kind") == "assignment")
    meetings_count = sum(1 for item in items if item.get("kind") == "meeting")
    teams_scanned = sorted({item.get("team_name") for item in items if item.get("team_name")})
    summary = {
        "status": "dry_run" if dry_run else "ok",
        "browser_backend": raw.get("browser_backend", selected_backend),
        "teams_origin": teams_origin,
        "synced_at": now_epoch,
        "items_count": len(items),
        "cached_items_count": len(items) if dry_run else len(merged_items),
        "teams_scanned": teams_scanned,
        "channel_posts_count": channel_posts_count,
        "assignments_count": assignments_count,
        "meetings_count": meetings_count,
        "academic_count": academic_count,
        "new_academic_count": (sum(1 for item in items if item.get("is_academic") and item.get("item_id") not in
                                   {old.get("item_id") for old in previous_items}) if previous is not None else 0),
    }
    if dry_run:
        summary["items"] = items
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="sync", choices=("sync",))
    parser.add_argument("--max-items", type=int, default=30)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--local-content", action="store_true")
    parser.add_argument("--browser", choices=("cdp", "ego"), default=None)
    parser.add_argument("--cdp-url", default=None)
    args = parser.parse_args(argv)
    try:
        res = sync_teams(
            max_items=args.max_items,
            browser_backend=args.browser,
            cdp_url=args.cdp_url,
            dry_run=args.dry_run,
        )
        emit(res)
        return 0
    except (MoodleError, OSError, ValueError) as exc:
        emit(failure(exc, step="teams-sync"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
