"""Explicit local read-only acquisition into the DPAPI snapshot store."""
import argparse
import json
import os
import time

from .account_identity import load_pin
from .academic_changes import compare
from .backends import EgoBackend
from .local_fs import REDIRECT_HINT, AppDataRedirectedError
from .client import MoodleError
from .snapshot_codec import MAX_RECORDS, snapshot_status, validate_snapshot
from .ego_runtime import runtime_dir
from .snapshot_store import _acquisition_lock, _periodic_lock, _read_snapshot, _record_sync_failure, _write_snapshot

COURSE_PAGE_SIZE = 100
EVENT_PAGE_SIZE = 50
MAX_COURSES_PER_SYNC = 50
EVENT_WINDOW_SECONDS = 365 * 86400
TRANSIENT_ERRORS = {"request_failed", "rate_limited", "browser_busy", "ego_unavailable", "cdp_unavailable", "sync_busy"}
CONTROL_CHECK_SECONDS = 15
_SECURITY_STATES = {"login_required": "auth_required", "user_control": "handoff_required", "session_changed": "handoff_required"}
_WAIT_FOR_USER = {"auth_required", "handoff_required", "recovery_required", "account_mismatch", "account_unverified"}


def _require_sync_opt_in():
    if (os.getenv("MMU_BACKEND") not in {"browser", "ego"} or os.getenv("MMU_ALLOW_REAL_DATA") != "yes"
            or os.getenv("MMU_EGO_TARGET", "dedicated") != "dedicated"):
        raise MoodleError("real_data_disabled", "Snapshot refresh requires explicit browser authorization and the dedicated local profile.")


def _call(backend, function, params=None):
    result = backend.call(function, params, refresh=True)
    if isinstance(result, dict) and isinstance(result.get("error"), dict):
        error = result["error"]
        raise MoodleError(error.get("code", "sync_failed"), "The local Moodle request failed.")
    return result


def _courses(backend):
    records = []
    seen = set()
    offset = 0
    complete = False
    for _ in range((MAX_RECORDS + COURSE_PAGE_SIZE - 1) // COURSE_PAGE_SIZE):
        result = _call(backend, "core_course_get_enrolled_courses_by_timeline_classification", {
            "classification": "all", "limit": COURSE_PAGE_SIZE, "offset": offset,
        })
        if not isinstance(result, dict) or not isinstance(result.get("courses"), list) or len(result["courses"]) > COURSE_PAGE_SIZE:
            raise MoodleError("invalid_response", "The enrolled course response was invalid.")
        page = result["courses"]
        for course in page:
            if not isinstance(course, dict) or type(course.get("id")) is not int or not 0 < course["id"] <= 2147483647:
                raise MoodleError("invalid_response", "The enrolled course response was invalid.")
            name = course.get("fullname", course.get("name"))
            if not isinstance(name, str) or not 1 <= len(name) <= 500 or course["id"] in seen:
                raise MoodleError("invalid_response", "The enrolled course response was invalid.")
            seen.add(course["id"])
            records.append({"id": course["id"], "name": name})
            if len(records) == MAX_RECORDS:
                break
        if len(records) == MAX_RECORDS:
            break
        if len(page) < COURSE_PAGE_SIZE:
            complete = True
            break
        next_offset = result.get("nextoffset", offset + len(page))
        if type(next_offset) is not int or next_offset <= offset or next_offset < offset + len(page):
            raise MoodleError("invalid_response", "Course pagination did not advance safely.")
        offset = next_offset
    return records, complete


def _event_record(raw):
    if not isinstance(raw, dict) or type(raw.get("id")) is not int or not 0 < raw["id"] <= 2147483647:
        raise MoodleError("invalid_response", "The calendar response was invalid.")
    name = raw.get("name")
    event_time = raw.get("timesort", raw.get("timestart"))
    course_value = raw.get("courseid", raw.get("course", 0))
    course_id = course_value.get("id") if isinstance(course_value, dict) else 0 if course_value is None else course_value
    if type(course_id) is not int or course_id < 0:
        raise MoodleError("invalid_response", "The calendar response was invalid.")
    if not isinstance(name, str) or not 1 <= len(name) <= 500 or type(event_time) is not int or not 0 < event_time <= 4102444800:
        raise MoodleError("invalid_response", "The calendar response was invalid.")
    return {"id": raw["id"], "name": name, "time": event_time, "course_id": course_id}


def _events(backend, start, end, *, source_metadata=None, include_intro=False):
    records = []
    seen = set()
    cursor = 0
    cursors = {0}
    limit_reached = False
    for _ in range((MAX_RECORDS + EVENT_PAGE_SIZE - 1) // EVENT_PAGE_SIZE):
        result = _call(backend, "core_calendar_get_action_events_by_timesort", {
            "timesortfrom": start, "timesortto": end, "aftereventid": cursor, "limitnum": EVENT_PAGE_SIZE,
        })
        if not isinstance(result, dict) or not isinstance(result.get("events"), list) or len(result["events"]) > EVENT_PAGE_SIZE:
            raise MoodleError("invalid_response", "The calendar response was invalid.")
        page = result["events"]
        for raw in page:
            event = _event_record(raw)
            if event["id"] in seen:
                raise MoodleError("invalid_response", "Calendar pagination repeated an event.")
            seen.add(event["id"])
            if start <= event["time"] <= end:
                records.append(event)
                if source_metadata is not None:
                    details = {
                        field: raw.get(field) for field in ("eventtype", "timestart", "timemodified")
                    }
                    action = raw.get("action")
                    if isinstance(action, dict):
                        details["action_url"] = action.get("url")
                    if include_intro:
                        details["description"] = raw.get("description")
                        details["descriptionformat"] = raw.get("descriptionformat")
                    source_metadata[event["id"]] = details
                if len(records) == MAX_RECORDS:
                    limit_reached = True
                    break
        if limit_reached or len(page) < EVENT_PAGE_SIZE:
            break
        next_cursor = page[-1]["id"]
        lastid = result.get("lastid")
        if (lastid is not None and (type(lastid) is not int or lastid != next_cursor)) or next_cursor in cursors:
            raise MoodleError("invalid_response", "Calendar pagination did not advance safely.")
        cursors.add(next_cursor)
        cursor = next_cursor
    else:
        limit_reached = True
    return records, limit_reached


def _course_modules(backend, courses):
    assignments = []
    materials = []
    truncated = False
    for index, course in enumerate(courses):
        result = _call(backend, "core_courseformat_get_state", {"courseid": course["id"]})
        if not isinstance(result, dict) or result.get("complete") is not False or result.get("coverage") != "visible_course_module_metadata_only":
            raise MoodleError("invalid_response", "Visible course module metadata was unavailable or incomplete.")
        for source, category in ((result.get("assignments"), "assignments"), (result.get("materials"), "materials")):
            if not isinstance(source, list):
                raise MoodleError("invalid_response", "Visible course module metadata was invalid.")
            target = assignments if category == "assignments" else materials
            ids = {item["id"] for item in target}
            for item in source:
                if (not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] <= 0
                        or type(item.get("sectionnumber")) is not int or item["sectionnumber"] < 0
                        or not isinstance(item.get("name"), str) or not 1 <= len(item["name"]) <= 500
                        or (category == "assignments" and item.get("module") != "assign")
                        or (category == "materials" and item.get("module") not in {"resource", "folder", "url", "page", "book", "imscp"})
                        or item["id"] in ids):
                    raise MoodleError("invalid_response", "Visible course module metadata was invalid.")
                ids.add(item["id"])
                if len(target) < MAX_RECORDS:
                    target.append({"id": item["id"], "name": item["name"], "course_id": course["id"], "module": item["module"], "sectionnumber": item["sectionnumber"]})
                else:
                    truncated = True
        if len(assignments) >= MAX_RECORDS and len(materials) >= MAX_RECORDS:
            truncated = True
            break
        if index + 1 >= MAX_COURSES_PER_SYNC and index + 1 < len(courses):
            truncated = True
            break
    course_limit = len(courses) > MAX_COURSES_PER_SYNC
    return assignments, materials, truncated or course_limit


def refresh_snapshot(*, backend=None, now=None):
    _require_sync_opt_in()
    try:
        with _acquisition_lock():
            return _refresh_snapshot(backend=backend, now=now)
    except ValueError as error:
        if str(error) == "snapshot_busy":
            raise MoodleError("sync_busy", "Another snapshot refresh is in progress.") from None
        raise MoodleError("snapshot_invalid", "Snapshot storage is unavailable or invalid.") from None


def _refresh_snapshot(*, backend, now):
    pin = load_pin()
    attempted_at = int(time.time()) if now is None else now
    try:
        try:
            previous = _read_snapshot(pin)
        except FileNotFoundError:
            previous = None
        if previous is not None and previous["paused"]:
            raise MoodleError("snapshot_paused", "Snapshot synchronization is paused.")
        selected = backend if backend is not None else EgoBackend()
        health = _call(selected, "core_webservice_get_site_info")
        if not isinstance(health, dict) or health.get("session_hint") is not True:
            raise MoodleError("login_required", "The pinned Moodle session is unavailable.")
        courses, courses_complete = _courses(selected)
        end = min(attempted_at + EVENT_WINDOW_SECONDS, 4102444800)
        events, events_truncated = _events(selected, attempted_at, end)
        assignments, materials, modules_truncated = _course_modules(selected, courses)
        completed_at = int(time.time()) if now is None else now
        coverage = {
            "courses": "moodle_timeline_all_exhausted" if courses_complete else "limit_reached",
            "events": "limit_reached" if events_truncated else "moodle_action_events_window_only",
            "assignments": "limit_reached" if modules_truncated else "visible_course_module_metadata_only",
            "materials": "limit_reached" if modules_truncated else "visible_course_module_metadata_only",
            "announcements": "unsupported",
            "documents": "not_downloaded",
        }
        candidate = {
            "version": 3,
            "account_id": pin,
            "synced_at": completed_at,
            "last_attempt": max(attempted_at, completed_at),
            "last_error": None,
            "paused": False,
            "courses": courses,
            "events": events,
            "assignments": assignments,
            "materials": materials,
            "coverage": coverage,
            "window": {"from": attempted_at, "to": end},
        }
        candidate["changes"] = compare(previous, candidate)
        final_health = _call(selected, "core_webservice_get_site_info")
        if not isinstance(final_health, dict) or final_health.get("session_hint") is not True:
            raise MoodleError("login_required", "The pinned Moodle session changed before snapshot commit.")
        validate_snapshot(candidate, pin, now=max(int(time.time()), completed_at))
        _write_snapshot(candidate, pin)
        return {"status": "ok", **snapshot_status(candidate, pin, now=completed_at)}
    except Exception as error:
        if isinstance(error, MoodleError):
            code = error.code
        elif isinstance(error, ValueError) and str(error) == "snapshot_paused":
            code = "snapshot_paused"
        else:
            code = "sync_failed"
        if code != "account_not_pinned":
            try:
                _record_sync_failure(pin, code, attempted_at)
            except ValueError as store_error:
                if str(store_error) == "snapshot_paused":
                    code = "snapshot_paused"
                else:
                    code = "sync_failed"
            except Exception:
                code = "sync_failed"
        transport = error.transport if isinstance(error, MoodleError) and code == error.code else None
        raise MoodleError(code, "Snapshot refresh stopped; no partial Moodle results were committed.", transport=transport) from None


def _blocked_status(*, directory=None, snapshot=None):
    directory = runtime_dir() if directory is None else directory
    if (directory / "shared-archive-intent.json").exists() or (directory / "recovery-required").exists():
        return "recovery_required"
    if snapshot is None:
        pin = load_pin()
        try:
            snapshot = _read_snapshot(pin)
        except FileNotFoundError:
            snapshot = {}
    if snapshot.get("paused"):
        return "paused"
    if (directory / "dedicated-session-review").exists():
        error = snapshot.get("last_error")
        state = _SECURITY_STATES.get(error, error)
        return state if state in _WAIT_FOR_USER else "handoff_required"
    return None


def _periodic_sync(interval, *, publish, sleep, log=None, track_content=False, track_open_content=False):
    last_state = None
    retry = 0
    while True:
        started_at = int(time.time())
        attempted = False
        delay = interval
        transport = {}
        content_receipt = None
        calendar_receipt = None
        calendar_snapshot = None
        deadline_cache_receipt = None
        open_content_receipt = None
        try:
            state = _blocked_status()
            if state:
                delay = CONTROL_CHECK_SECONDS
                retry = 0
            else:
                attempted = True
                receipt = refresh_snapshot()
                state = "ok"
                retry = 0
        except MoodleError as error:
            transport = error.transport
            state = _SECURITY_STATES.get(error.code, error.code)
            if error.code in TRANSIENT_ERRORS and retry < 2:
                delay = min(interval, (60 if error.code == "rate_limited" else 30) * 2**retry)
                retry += 1
            else:
                retry = 0
                if state in _WAIT_FOR_USER:
                    delay = CONTROL_CHECK_SECONDS
        if state == "ok":
            publish({"status": state, "last_successful_sync": receipt["last_successful_sync"]})
            if track_content:
                from .tracked_content import refresh_tracked_cards
                try:
                    content_receipt = refresh_tracked_cards()
                except (MoodleError, OSError, ValueError):
                    content_receipt = {"status": "unavailable", "coverage": "partial"}
                publish({"status": "content_refresh", "content": content_receipt})
                if content_receipt.get("status") == "ok":
                    from .deadline_source import verify_deadline_source
                    try:
                        if _blocked_status():
                            calendar_receipt = {"status": "skipped"}
                            deadline_cache_receipt = {"status": "skipped"}
                        else:
                            verified = verify_deadline_source(include_assignment_intro=True, track_changes=True, cache_deadlines=True)
                            calendar_snapshot = verified.get("snapshot_at")
                            tracking = verified.get("assignment_intro_tracking", {})
                            if type(calendar_snapshot) is not int or calendar_snapshot <= 0:
                                calendar_receipt = {"status": "unavailable"}
                                deadline_cache_receipt = {"status": "unavailable"}
                            else:
                                calendar_receipt = {"status": tracking.get("status", "unavailable")}
                                deadline_cache_receipt = {"status": verified.get("deadline_caching", {}).get("status", "unavailable")}
                    except (MoodleError, OSError, ValueError):
                        calendar_receipt = {"status": "unavailable"}
                        deadline_cache_receipt = {"status": "unavailable"}
                else:
                    calendar_receipt = {"status": "skipped"}
                    deadline_cache_receipt = {"status": "skipped"}
                publish({"status": "calendar_intro_refresh", "calendar": calendar_receipt})
                publish({"status": "deadline_cache_refresh", "deadline": deadline_cache_receipt})
            if track_open_content:
                from .refresh_open_content import refresh as refresh_open
                try:
                    open_content_receipt = refresh_open()
                except (MoodleError, OSError, ValueError):
                    open_content_receipt = {"status": "unavailable", "coverage": "partial", "attempted": 0}
                publish({"status": "open_content_refresh", "content": open_content_receipt})
        elif state != last_state:
            publish({"status": state})
        if log is not None and (attempted or state != last_state):
            entry = {
                "status": state, "checked_at": started_at, "logged_at": int(time.time()),
                "attempted": attempted, "next_check_seconds": delay,
            }
            if state == "ok":
                entry["last_successful_sync"] = receipt["last_successful_sync"]
            if transport:
                entry["transport"] = transport
            log(entry)
            if content_receipt is not None:
                outcome = content_receipt.get("status")
                allowed = _WAIT_FOR_USER | {"ok", "unavailable", "incomplete", "paused", "fresh_unpaused_snapshot_required"}
                content_entry = {"status": "content_refresh", "outcome": outcome if outcome in allowed else "unavailable",
                                 "logged_at": int(time.time()), "snapshot_sync": receipt["last_successful_sync"]}
                attempted_count = content_receipt.get("attempted")
                if type(attempted_count) is int and 0 <= attempted_count <= 3:
                    content_entry["attempted"] = attempted_count
                log(content_entry)
            if calendar_receipt is not None:
                outcome = calendar_receipt.get("status")
                allowed = {"checked", "calendar_window_incomplete", "unavailable", "snapshot_changed", "skipped"}
                log({"status": "calendar_intro_refresh", "outcome": outcome if outcome in allowed else "unavailable",
                     "logged_at": int(time.time()), "snapshot_sync": calendar_snapshot or receipt["last_successful_sync"]})
            if deadline_cache_receipt is not None:
                outcome = deadline_cache_receipt.get("status")
                allowed = {"checked", "incomplete", "calendar_window_incomplete", "unavailable", "snapshot_changed", "skipped"}
                log({"status": "deadline_cache_refresh", "outcome": outcome if outcome in allowed else "unavailable",
                     "logged_at": int(time.time()), "snapshot_sync": calendar_snapshot or receipt["last_successful_sync"]})
            if open_content_receipt is not None:
                outcome = open_content_receipt.get("status")
                allowed = _WAIT_FOR_USER | {"ok", "unavailable", "incomplete", "paused", "no_open_assignment", "no_cached_sources", "assignment_not_identified"}
                count = open_content_receipt.get("attempted")
                entry = {"status": "open_content_refresh", "outcome": outcome if outcome in allowed else "unavailable", "logged_at": int(time.time())}
                if type(count) is int and 0 <= count <= 3:
                    entry["attempted"] = count
                log(entry)
        last_state = state
        sleep(delay)


def main():
    parser = argparse.ArgumentParser(
        description="Refresh the local DPAPI-encrypted snapshot from the dedicated, agent-owned Ego Space.",
        epilog="Use scripts/agent.ps1 refresh or scripts/agent.ps1 sync-loop -IntervalMinutes 30 on Windows.",
    )
    parser.add_argument("action", choices=("refresh", "loop"))
    parser.add_argument("--interval-minutes", type=int, default=30, help="Periodic interval, 15 to 1440 minutes.")
    parser.add_argument("--append-status-log", action="store_true", help="Append sanitized loop outcomes to the local runtime log.")
    parser.add_argument("--track-content", action="store_true", help="After each successful snapshot, refresh tracked cards and verified Calendar introductions locally.")
    parser.add_argument("--track-open-content", action="store_true", help="After each successful snapshot, refresh previously cached sources from the already-open assignment.")
    args = parser.parse_args()
    if not 15 <= args.interval_minutes <= 1440:
        parser.error("--interval-minutes must be within 15..1440")

    def publish(state):
        if state["status"] == "auth_required":
            state = {**state, "user_action": "Please log in to MMU eBwise (Moodle SSO/MFA) in the dedicated Chrome window, then retry refresh."}
        print(json.dumps(state, separators=(",", ":")), flush=True)

    def append_status(state):
        with (runtime_dir() / "periodic-status.log").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(state, separators=(",", ":")) + "\n")

    try:
        if args.action == "refresh":
            publish(refresh_snapshot())
        else:
            _require_sync_opt_in()
            with _periodic_lock():
                if args.append_status_log:
                    append_status({"status": "started", "logged_at": int(time.time()),
                                   "interval_minutes": args.interval_minutes, "pid": os.getpid()})
                _periodic_sync(args.interval_minutes * 60, publish=publish, sleep=time.sleep,
                               log=append_status if args.append_status_log else None, track_content=args.track_content,
                               track_open_content=args.track_open_content)
    except KeyboardInterrupt:
        publish({"status": "stopped"})
    except MoodleError as error:
        publish({"status": "auth_required" if error.code == "login_required" else "unavailable", "error": error.code,
                 **({"transport": error.transport} if error.transport else {})})
        raise SystemExit(1) from None
    except ValueError as error:
        publish({"status": "unavailable", "error": "sync_loop_busy" if str(error) == "snapshot_busy" else "snapshot_invalid"})
        raise SystemExit(1) from None
    except OSError as error:
        publish({"status": "unavailable", "error": "app_data_redirected" if isinstance(error, AppDataRedirectedError) else "local_storage_unavailable",
                 **({"hint": REDIRECT_HINT} if isinstance(error, AppDataRedirectedError) else {})})
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
