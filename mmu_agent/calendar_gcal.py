"""Google Calendar CLI/provider adapter, diff classification, TBA downgrade guard, and write gates."""
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import gcal_provider
from .calendar_plan import _REMINDERS_PROVIDER_HINT, _reminders_requested
from .client import MoodleError
from .ego_runtime import saved_calendar_target

_SYNC_KEY_RE = re.compile(r"\[MMU-SYNC-KEY:\s*([^\]]+)\]")
_CMD_SHIM_TRANSLATION = str.maketrans({
    "&": "＆",
    "|": "｜",
    "<": "＜",
    ">": "＞",
    "^": "＾",
    '"': "＂",
    "!": "！",
    "(": "（",
    ")": "）",
    "%": "％",
})

SEARCH_LIMIT = 250
_AUTH_ERRORS = {
    "login_required", "account_mismatch", "account_unverified", "session_changed",
    "account_not_pinned", "origin_mismatch", "space_mismatch",
}
_GATE_HINTS = {
    "account_mismatch": "The local snapshot belongs to a different account than the bound one. Run mmu.cmd verify-account, then refresh.",
    "snapshot_paused": "Sync is paused. Run mmu.cmd resume, then refresh.",
    "snapshot_never_synced": "No successful refresh yet. Run mmu.cmd refresh first.",
    "last_refresh_failed_auth": (
        "The last refresh failed because the eBwise session is not signed in or not the bound account. "
        "Sign in again in the dedicated window, run mmu.cmd refresh, then retry."
    ),
}
_NOT_CONNECTED_CODES = {"gcalendar_auth_required", "gcalendar_unavailable", "gcalendar_token_error"}


class CalendarSyncStopped(Exception):
    """A calendar run stopped with a structured, already-safe JSON payload."""

    def __init__(self, payload):
        super().__init__(payload.get("error", "calendar_sync_stopped"))
        self.payload = payload


class CalendarWriteIncomplete(CalendarSyncStopped):
    """Some Google Calendar writes may have happened, but the run did not finish cleanly."""


class CalendarWriteBlocked(CalendarSyncStopped):
    """The local data is not trustworthy enough to write to Google Calendar; nothing was written."""


class _ExistingEvents(dict):
    truncated = False


def _resolve_gcalendar_exe(cmd_path, *, home_fn=Path.home):
    """Resolve the underlying gcalendar-*.exe binary behind a Windows .cmd/.bat launcher."""
    path = Path(cmd_path)
    if path.suffix.lower() not in (".cmd", ".bat"):
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    # Follow a one-hop wrapper shim (e.g. ~/.gemini/antigravity/bin/gcalendar.cmd).
    call_match = re.search(r'^\s*call\s+"([^"]+\.(?:cmd|bat))"', text, re.IGNORECASE | re.MULTILINE)
    if call_match:
        target = Path(call_match.group(1))
        if target.is_file() and target != path:
            try:
                text = target.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return None

    app_data_env = os.environ.get("ANTIGRAVITY_APP_DATA_DIR", "").strip()
    app_data = Path(app_data_env) if app_data_env else (home_fn() / ".gemini" / "antigravity")
    bin_dir = app_data / "plugin_data" / "gcalendar" / "bin"

    ver_match = re.search(r'set\s+"?CLI_VERSION=([^"\r\n]+)"?', text, re.IGNORECASE)
    if ver_match:
        candidate = bin_dir / f"gcalendar-{ver_match.group(1).strip()}.exe"
        if candidate.is_file():
            return [str(candidate)]

    try:
        candidates = [p for p in bin_dir.glob("gcalendar-*.exe") if p.is_file()]
        if candidates:
            latest = max(candidates, key=lambda p: p.stat().st_mtime)
            return [str(latest)]
    except OSError:
        return None
    return None


def _find_gcalendar(*, which_fn=shutil.which, home_fn=Path.home, resolve_exe_fn=None):
    resolver = resolve_exe_fn or (lambda p: _resolve_gcalendar_exe(p, home_fn=home_fn))
    found = which_fn("gcalendar")
    if found:
        return resolver(found) or [found]
    fallback = home_fn() / ".gemini" / "config" / "plugins" / "gcalendar" / "skills" / "gcalendar" / "scripts" / "gcalendar.cmd"
    if fallback.is_file():
        return resolver(fallback) or [str(fallback)]
    raise MoodleError(
        "gcalendar_unavailable",
        "No Google Calendar provider. Run .\\mmu.cmd calendar-sync (it connects first) or .\\mmu.cmd export-ics (zero setup).",
    )


def _sanitize_for_cmd_shim(args):
    """Avoid Windows cmd.exe truncation and metacharacter expansion when calling .cmd shims."""
    cleaned = []
    for arg in args:
        text = str(arg).replace("\r\n", "\n").replace("\r", "\n").translate(_CMD_SHIM_TRANSLATION)
        if "\n" in text:
            text = " · ".join(line.strip() for line in text.splitlines() if line.strip())
        cleaned.append(text)
    return cleaned


def _run_gcal(args, *, find_gcalendar_fn=_find_gcalendar, run_fn=subprocess.run):
    exe = find_gcalendar_fn()
    is_cmd = exe[0].lower().endswith((".cmd", ".bat"))
    final_args = _sanitize_for_cmd_shim(args) if is_cmd else [str(a) for a in args]
    cmd = exe + final_args
    try:
        proc = run_fn(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45, check=False)
    except subprocess.TimeoutExpired:
        # A timed-out write may still have reached Google Calendar; callers report it as such.
        raise MoodleError("gcalendar_timeout", "gcalendar did not answer within 45 seconds.") from None
    except OSError:
        raise MoodleError("gcalendar_unavailable", "gcalendar could not be started.") from None
    if proc.returncode != 0:
        raise MoodleError("gcalendar_error", (proc.stderr or proc.stdout or "gcalendar command failed").strip()[:400])
    return proc.stdout


def _as_series_row(row):
    """Map an occurrence of a recurring event to its series (the id the timetable sync saved)."""
    series_id = row.get("recurringEventId")
    if isinstance(series_id, str) and series_id and series_id != row["id"]:
        return {**row, "id": series_id, "occurrence_id": row["id"]}
    return row


def fetch_existing_mmu_events(
    calendar_id="primary",
    *,
    provider_select_fn=gcal_provider.select,
    run_gcal_fn=_run_gcal,
    find_gcalendar_fn=_find_gcalendar,
    search_limit=SEARCH_LIMIT,
):
    existing = _ExistingEvents()
    existing.provider = provider_select_fn(run_gcal_fn, find_gcalendar_fn)
    rows = existing.provider.search_events(calendar_id, max_results=search_limit)
    more = isinstance(rows, dict) and bool(rows.get("nextPageToken"))
    if isinstance(rows, dict):
        rows = rows.get("items", rows.get("events"))
    if not isinstance(rows, list):
        raise MoodleError("gcalendar_invalid_response", "gcalendar search returned an invalid event list.")
    existing.truncated = more or len(rows) >= search_limit
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"].strip():
            raise MoodleError("gcalendar_invalid_response", "gcalendar search returned an invalid event.")
        desc = row.get("description") or ""
        if not isinstance(desc, str):
            raise MoodleError("gcalendar_invalid_response", "gcalendar search returned an invalid description.")
        m = _SYNC_KEY_RE.search(desc)
        if m:
            key = m.group(1).strip()
            if key.startswith("class:"):
                # Weekly classes come back as one row per occurrence; they all belong to one series.
                row = _as_series_row(row)
            if key in existing and existing[key]["id"] != row["id"]:
                raise MoodleError("gcalendar_duplicate_key", "Multiple remote events share an MMU sync key.")
            existing[key] = row
    return existing


def existing_for_plan(calendar_id, plan, state, *, fetch_fn=fetch_existing_mmu_events):
    """Remote MMU events by sync key. When the search hit its limit, fall back to locally saved
    event IDs so events beyond the limit are updated in place instead of duplicated."""
    existing = fetch_fn(calendar_id)
    truncated = bool(getattr(existing, "truncated", False))
    # Events created under an older key (e.g. before a correction) are reused and re-keyed in place.
    claimed = {row.get("id") for key, row in existing.items() if any(ev["sync_key"] == key for ev in plan)}
    for ev in plan:
        if ev["sync_key"] in existing:
            continue
        for old_key in ev.get("legacy_keys") or []:
            row = existing.get(old_key)
            if row is not None and row.get("id") not in claimed:
                existing[ev["sync_key"]] = row
                claimed.add(row.get("id"))
                break
            saved = state.get(old_key)
            if truncated and saved and saved.get("event_id") and saved["event_id"] not in claimed:
                existing[ev["sync_key"]] = {"id": saved["event_id"], "_from_state": True}
                claimed.add(saved["event_id"])
                break
    if truncated:
        for ev in plan:
            local = state.get(ev["sync_key"])
            if ev["sync_key"] not in existing and local and local.get("event_id"):
                existing[ev["sync_key"]] = {"id": local["event_id"], "_from_state": True}
        if any(ev["sync_key"] not in existing for ev in plan):
            raise MoodleError("gcalendar_search_incomplete", "Search was truncated and some events cannot be identified safely.")
    return existing, truncated


def _is_tba_downgrade(ev, remote):
    """True when a planned date-only TBA marker would overwrite an existing timed event on the same date."""
    if not isinstance(remote, dict) or remote.get("_from_state"):
        return False
    ev_start = str(ev.get("start") or "")
    ev_end = str(ev.get("end") or "")
    ev_summary = str(ev.get("summary") or "")
    is_planned_tba = (
        ev_start.endswith("T08:00:00+08:00") and ev_end.endswith("T08:30:00+08:00")
    ) or "(时间未公布)" in ev_summary or "(time TBA)" in ev_summary
    if not is_planned_tba:
        return False
    r_start = str((remote.get("start") or {}).get("dateTime") or "")
    r_end = str((remote.get("end") or {}).get("dateTime") or "")
    r_summary = str(remote.get("summary") or "")
    if not r_start or not r_end or r_start[:10] != ev_start[:10]:
        return False
    remote_is_tba = (
        ("T08:00:00" in r_start and "T08:30:00" in r_end)
        or "(时间未公布)" in r_summary
        or "(time TBA)" in r_summary
    )
    return not remote_is_tba


def classify_plan(plan, existing, state):
    """Split planned events into create / update / skip without writing anything."""
    actions = []
    for ev in plan:
        remote = existing.get(ev["sync_key"])
        local = state.get(ev["sync_key"])
        if remote is None:
            action = "create"
        elif local and local.get("event_id") == remote["id"] and local.get("fingerprint") == ev["fingerprint"]:
            action = "skip"
        elif _is_tba_downgrade(ev, remote):
            action = "skip"
        else:
            action = "update"
        actions.append((action, ev))
    return actions


def write_gate(snapshot, pin):
    """Return None when calendar writes are allowed, else a reason code (degraded-cache rules)."""
    from .account_identity import canonical_user_id
    snapshot = snapshot or {}
    if "account_id" in snapshot and snapshot["account_id"] != canonical_user_id(pin):
        return "account_mismatch"
    if snapshot.get("paused"):
        return "snapshot_paused"
    if snapshot.get("last_error") in _AUTH_ERRORS:
        return "last_refresh_failed_auth"
    if not snapshot.get("synced_at"):
        return "snapshot_never_synced"
    return None


def _gate_or_raise(snapshot, pin, *, write_gate_fn=write_gate):
    reason = write_gate_fn(snapshot, pin)
    if reason:
        raise CalendarWriteBlocked({
            "status": "blocked",
            "error": "calendar_write_blocked",
            "reason": reason,
            "writes_performed": 0,
            "hint": _GATE_HINTS[reason],
        })


def _scheduled_calendar_write_gate(calendar_id):
    """Background writes require existing consent and must target the saved calendar."""
    if os.getenv("MMU_SCHEDULED_RUN") != "1":
        return
    from .ego_runtime import is_module_enabled
    if not is_module_enabled("calendar_auto_write"):
        raise CalendarWriteBlocked({
            "status": "blocked",
            "error": "calendar_write_blocked",
            "reason": "calendar_auto_write_not_authorized",
            "writes_performed": 0,
            "hint": "Run .\\mmu.cmd calendar-sync interactively to review the changes and authorize background writes.",
        })
    if calendar_id != saved_calendar_target():
        raise CalendarWriteBlocked({
            "status": "blocked",
            "error": "calendar_write_blocked",
            "reason": "calendar_target_not_authorized",
            "writes_performed": 0,
            "hint": "Background sync writes only to the saved calendar. Run .\\mmu.cmd calendar-sync interactively.",
        })


def _reminders_provider_blocked(plan, existing):
    """True when the plan asks for event notifications but the selected provider cannot set them."""
    provider = getattr(existing, "provider", None)
    return _reminders_requested(plan) and not getattr(provider, "supports_reminders", False)


def _raise_if_reminders_unsupported(plan, existing):
    if _reminders_provider_blocked(plan, existing):
        raise CalendarWriteBlocked({
            "status": "blocked",
            "error": "calendar_write_blocked",
            "reason": "event_reminders_unsupported_provider",
            "writes_performed": 0,
            "hint": _REMINDERS_PROVIDER_HINT,
        })


def _incomplete_payload(error, stage, counters):
    created, updated, skipped = counters
    code = getattr(error, "code", None)
    detail = getattr(error, "message", None) or str(error)
    payload = {
        "status": "partial_failure",
        "error": code if isinstance(code, str) else "calendar_write_incomplete",
        "failed_stage": stage,
        "created_count": len(created),
        "updated_count": len(updated),
        "skipped_count": len(skipped),
        "events_may_exist_in_calendar": bool(created or updated) or stage == "calendar-write",
        "safe_retry": "Preview and check the calendar before retrying; a timed-out write may have succeeded.",
    }
    if isinstance(detail, str) and detail.strip():
        payload["detail"] = detail.strip()[:400]
    return payload
