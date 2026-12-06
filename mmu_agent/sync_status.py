"""Read-only diagnostics for the local Windows synchronization loop."""
import argparse
import errno
import json
import time

from .client import MoodleError, transport_diagnostics
from .ego_runtime import runtime_dir
from .snapshot_backend import SnapshotBackend, _require_local_opt_in
from .snapshot_codec import ERRORS
from .snapshot_store import _check_acl, _private_directory, _user_sid
from .snapshot_sync import _blocked_status, _WAIT_FOR_USER


_LOG_TAIL_BYTES = 64 * 1024
_LOG_STATES = ERRORS | {"ok", "started", "stopped", "auth_required", "handoff_required",
                       "paused", "sync_busy", "local_storage_unavailable"}
_CONTENT_STATES = _WAIT_FOR_USER | {"ok", "unavailable", "incomplete", "paused", "fresh_unpaused_snapshot_required"}


def _lock_state(path):
    try:
        path.lstat()
        _check_acl(path, _user_sid())
        with path.open("rb", buffering=0) as stream:
            try:
                # Windows denies reads into a byte range exclusively locked by another process.
                stream.read(1)
            except OSError as error:
                return "held" if error.errno == errno.EACCES else "unknown"
            return "free"
    except FileNotFoundError:
        return "absent"
    except (OSError, ValueError):
        return "unknown"


def _log_status(path, now):
    try:
        with path.open("rb") as stream:
            offset = max(0, stream.seek(0, 2) - _LOG_TAIL_BYTES)
            stream.seek(offset)
            data = stream.read(_LOG_TAIL_BYTES)
    except FileNotFoundError:
        return {"state": "absent"}
    except OSError:
        return {"state": "unreadable"}
    lines = data.split(b"\n")
    if offset:
        lines = lines[1:]
    latest = None
    success = None
    content = None
    calendar = None
    open_content = None
    deadline_refresh = None
    for line in lines[:-1]:
        try:
            entry = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(entry, dict) and entry.get("status") == "calendar_intro_refresh":
            outcome, logged_at, snapshot_sync = entry.get("outcome"), entry.get("logged_at"), entry.get("snapshot_sync")
            if (isinstance(outcome, str) and outcome in {"checked", "calendar_window_incomplete", "unavailable", "snapshot_changed", "skipped"}
                    and type(logged_at) is int and 0 < logged_at <= now + 60
                    and type(snapshot_sync) is int and 0 < snapshot_sync <= now + 60):
                calendar = {"outcome": outcome, "logged_at": logged_at, "snapshot_sync": snapshot_sync}
            continue
        if isinstance(entry, dict) and entry.get("status") == "deadline_cache_refresh":
            outcome, logged_at, snapshot_sync = entry.get("outcome"), entry.get("logged_at"), entry.get("snapshot_sync")
            if (isinstance(outcome, str) and outcome in {"checked", "incomplete", "calendar_window_incomplete", "unavailable", "snapshot_changed", "skipped"}
                    and type(logged_at) is int and 0 < logged_at <= now + 60
                    and type(snapshot_sync) is int and 0 < snapshot_sync <= now + 60):
                deadline_refresh = {"outcome": outcome, "logged_at": logged_at, "snapshot_sync": snapshot_sync}
            continue
        if isinstance(entry, dict) and entry.get("status") == "open_content_refresh":
            outcome, logged_at, count = entry.get("outcome"), entry.get("logged_at"), entry.get("attempted")
            allowed = _WAIT_FOR_USER | {"ok", "unavailable", "incomplete", "paused", "no_open_assignment", "no_cached_sources", "assignment_not_identified"}
            if isinstance(outcome, str) and outcome in allowed and type(logged_at) is int and 0 < logged_at <= now + 60:
                open_content = {"outcome": outcome, "logged_at": logged_at}
                if type(count) is int and 0 <= count <= 3:
                    open_content["attempted"] = count
            continue
        if isinstance(entry, dict) and entry.get("status") == "content_refresh":
            outcome, logged_at, snapshot_sync = entry.get("outcome"), entry.get("logged_at"), entry.get("snapshot_sync")
            if (isinstance(outcome, str) and outcome in _CONTENT_STATES and type(logged_at) is int
                    and 0 < logged_at <= now + 60 and type(snapshot_sync) is int and 0 < snapshot_sync <= now + 60):
                content = {"outcome": outcome, "logged_at": logged_at, "snapshot_sync": snapshot_sync}
                count = entry.get("attempted")
                if type(count) is int and 0 <= count <= 3:
                    content["attempted"] = count
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get("status"), str) or entry["status"] not in _LOG_STATES:
            continue
        latest = {"status": entry["status"]}
        transport = transport_diagnostics(entry.get("transport"))
        if transport:
            latest["transport"] = transport
        for field in ("checked_at", "logged_at"):
            value = entry.get(field)
            if type(value) is int and 0 < value <= now + 60:
                latest[field] = value
        delay = entry.get("next_check_seconds")
        if type(delay) is int and 0 < delay <= 86400:
            latest["next_check_seconds"] = delay
        epoch = entry.get("last_successful_sync")
        if entry["status"] == "ok" and type(epoch) is int and 0 < epoch <= now + 60:
            success = epoch
    return {"state": "readable" if latest else "no_valid_entries", "latest": latest, "last_successful_sync": success,
            **({"latest_content_refresh": content} if content else {}),
            **({"latest_calendar_intro_refresh": calendar} if calendar else {}),
            **({"latest_deadline_cache_refresh": deadline_refresh} if deadline_refresh else {}),
            **({"latest_open_content_refresh": open_content} if open_content else {})}


def status():
    _require_local_opt_in()
    runtime = runtime_dir(create=False)
    try:
        directory = _private_directory(create=False)
    except FileNotFoundError:
        return {"snapshot": {"state": "absent"}, "periodic_lock": "absent", "acquisition_lock": "absent",
                "acquisition_gate": _blocked_status(directory=runtime, snapshot={}) or "no_local_blocker"}
    observed = int(time.time())
    periodic = _lock_state(directory / "periodic.lock")
    acquisition = _lock_state(directory / "acquisition.lock")
    log = _log_status(runtime / "periodic-status.log", observed)
    try:
        snapshot = SnapshotBackend().call("core_webservice_get_site_info")["snapshot_status"]
        snapshot = {field: snapshot[field] for field in (
            "last_successful_sync", "last_attempt", "last_error", "paused", "freshness", "auth_status", "age_seconds")}
    except MoodleError as error:
        snapshot = {"state": "unavailable", "error": error.code}
    logged_success = log.get("last_successful_sync")
    snapshot_success = snapshot.get("last_successful_sync")
    gate = _blocked_status(directory=runtime, snapshot=snapshot)
    try:
        from .assignment_bundle import deadline_cache_status
        deadlines = deadline_cache_status()
    except (MoodleError, OSError, ValueError):
        deadlines = {"status": "unavailable", "complete": False}
    return {
        "checked_at": observed,
        "periodic_lock": periodic,
        "acquisition_lock": acquisition,
        "acquisition_gate": gate or ("unknown" if snapshot.get("state") == "unavailable" else "no_local_blocker"),
        "snapshot": snapshot,
        "periodic_log": log,
        "deadline_cache": deadlines,
        "snapshot_matches_periodic_success": (
            snapshot_success == logged_success if snapshot_success and logged_success else None
        ),
    }


def main():
    argparse.ArgumentParser(description=__doc__, epilog="Example: scripts/agent.ps1 sync-status").parse_args()
    try:
        print(json.dumps(status()))
    except (MoodleError, OSError, ValueError):
        print(json.dumps({"error": "sync_status_unavailable"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
