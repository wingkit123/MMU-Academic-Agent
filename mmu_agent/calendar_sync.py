"""Idempotent MMU eBwise -> Google Calendar sync & weekly academic digest."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import date, datetime
from pathlib import Path

from . import calendar_gcal as _gcal
from . import calendar_plan as _plan
from . import gcal_provider
from .account_identity import load_pin
from .announcement_parser import extract_announcement_notices, load_calendar_config
from .announcements_store import load_deep_cache
from .calendar_gcal import (
    _AUTH_ERRORS as _AUTH_ERRORS,
    _CMD_SHIM_TRANSLATION as _CMD_SHIM_TRANSLATION,
    _GATE_HINTS as _GATE_HINTS,
    _NOT_CONNECTED_CODES as _NOT_CONNECTED_CODES,
    _SYNC_KEY_RE as _SYNC_KEY_RE,
    SEARCH_LIMIT as SEARCH_LIMIT,
    CalendarSyncStopped as CalendarSyncStopped,
    CalendarWriteBlocked as CalendarWriteBlocked,
    CalendarWriteIncomplete as CalendarWriteIncomplete,
    _ExistingEvents as _ExistingEvents,
    _as_series_row as _as_series_row,
    _incomplete_payload as _incomplete_payload,
    _is_tba_downgrade as _is_tba_downgrade,
    _raise_if_reminders_unsupported as _raise_if_reminders_unsupported,
    _reminders_provider_blocked as _reminders_provider_blocked,
    _sanitize_for_cmd_shim as _sanitize_for_cmd_shim,
    _scheduled_calendar_write_gate as _scheduled_calendar_write_gate,
    classify_plan as classify_plan,
    write_gate as write_gate,
)
from .calendar_plan import (
    _ACRONYMS as _ACRONYMS,
    _ALERT_RE as _ALERT_RE,
    _CLIC_TIME_RE as _CLIC_TIME_RE,
    _CODE_PREFIX_RE as _CODE_PREFIX_RE,
    _DAY3_TO_DAY2 as _DAY3_TO_DAY2,
    _PROJECT_RE as _PROJECT_RE,
    _REMINDERS_PROVIDER_HINT as _REMINDERS_PROVIDER_HINT,
    _SMALL_WORDS as _SMALL_WORDS,
    _TEXT as _TEXT,
    _TIMETABLE_META_KEY as _TIMETABLE_META_KEY,
    _TIMETABLE_REVIEW_HINT as _TIMETABLE_REVIEW_HINT,
    _WEEKDAY_MAP as _WEEKDAY_MAP,
    MYT as MYT,
    REMINDER_PROFILE_DAYS as REMINDER_PROFILE_DAYS,
    _format_title_text as _format_title_text,
    _format_weekly_digest_text as _format_weekly_digest_text,
    _legacy_class_key as _legacy_class_key,
    _notice_overlaps_deadline as _notice_overlaps_deadline,
    _notice_reminder_days as _notice_reminder_days,
    _parse_clic_time as _parse_clic_time,
    _preview_hash as _preview_hash,
    _reminder_offsets as _reminder_offsets,
    _reminders_requested as _reminders_requested,
    _rfc3339 as _rfc3339,
    _saved_term_end_date as _saved_term_end_date,
    course_code as course_code,
    course_title as course_title,
    default_term_end_date as default_term_end_date,
    resolve_calendar_id as resolve_calendar_id,
    resolve_reminder_profile as resolve_reminder_profile,
    system_language as system_language,
)
from .clic_store import load_clic_cache
from .client import MoodleError
from .ego_runtime import (
    DEFAULT_CALENDAR_ID,
    describe_event_reminders,
    normalize_calendar_id,
    runtime_dir,
    saved_event_reminders,
)
from .local_fs import atomic_replace, emit, failure
from .outlook_calendar import load_outlook_notices
from .snapshot_backend import _require_local_opt_in
from .snapshot_store import _read_snapshot
from .syllabus_calendar import load_syllabus_notices, merge_notices


def calendar_language(config=None):
    return _plan.resolve_calendar_language(
        config,
        load_config_fn=load_calendar_config,
        state_path_fn=_state_path,
        system_language_fn=system_language,
    )


def _translator(lang=None):
    return _plan.make_translator(lang, language_fn=calendar_language)


def collect_deadlines(pin, *, now=None):
    return _plan.collect_deadlines(
        pin,
        now=now,
        read_snapshot_fn=_read_snapshot,
        load_deep_cache_fn=load_deep_cache,
    )


def build_calendar_plan(
    items,
    *,
    notices=None,
    now=None,
    include_past_hours=24,
    lang=None,
    reminder_profile=None,
    event_reminders=None,
):
    return _plan.build_calendar_plan(
        items,
        notices=notices,
        now=now,
        include_past_hours=include_past_hours,
        lang=lang,
        reminder_profile=reminder_profile,
        event_reminders=event_reminders,
        translator_fn=_translator,
        resolve_profile_fn=resolve_reminder_profile,
    )


def configured_term_end_date():
    return _plan.configured_term_end_date(load_config_fn=load_calendar_config)


def build_timetable_plan(
    clic_data,
    *,
    courses_map=None,
    start_date=None,
    term_end_date=None,
    duration_minutes=120,
    term_code=None,
    lang=None,
    event_reminders=None,
):
    return _plan.build_timetable_plan(
        clic_data,
        courses_map=courses_map,
        start_date=start_date,
        term_end_date=term_end_date,
        duration_minutes=duration_minutes,
        term_code=term_code,
        lang=lang,
        event_reminders=event_reminders,
        translator_fn=_translator,
        configured_term_end_fn=configured_term_end_date,
    )


def _resolve_gcalendar_exe(cmd_path):
    return _gcal._resolve_gcalendar_exe(cmd_path, home_fn=Path.home)


def _find_gcalendar():
    return _gcal._find_gcalendar(
        which_fn=shutil.which,
        home_fn=Path.home,
        resolve_exe_fn=_resolve_gcalendar_exe,
    )


def _run_gcal(args):
    return _gcal._run_gcal(args, find_gcalendar_fn=_find_gcalendar, run_fn=subprocess.run)


def _fetch_existing_mmu_events(calendar_id="primary"):
    return _gcal.fetch_existing_mmu_events(
        calendar_id,
        provider_select_fn=gcal_provider.select,
        run_gcal_fn=_run_gcal,
        find_gcalendar_fn=_find_gcalendar,
        search_limit=SEARCH_LIMIT,
    )


def _existing_for_plan(calendar_id, plan, state):
    return _gcal.existing_for_plan(calendar_id, plan, state, fetch_fn=_fetch_existing_mmu_events)


def _gate_or_raise(snapshot, pin):
    return _gcal._gate_or_raise(snapshot, pin, write_gate_fn=write_gate)


def _is_primary(calendar_id):
    return calendar_id in (None, DEFAULT_CALENDAR_ID)


def _state_path(calendar_id=DEFAULT_CALENDAR_ID):
    """Local sync state per target calendar. "primary" keeps the original file name; any other
    calendar gets its own file named by a hash of its ID, so it never reuses primary event IDs."""
    if _is_primary(calendar_id):
        return runtime_dir() / "calendar-sync-state.json"
    digest = hashlib.sha256(str(calendar_id).encode("utf-8")).hexdigest()[:24]
    return runtime_dir() / f"calendar-sync-state-{digest}.json"


def _load_state(calendar_id=DEFAULT_CALENDAR_ID):
    path = _state_path() if _is_primary(calendar_id) else _state_path(calendar_id)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(state, calendar_id=DEFAULT_CALENDAR_ID):
    path = _state_path() if _is_primary(calendar_id) else _state_path(calendar_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    atomic_replace(tmp, path)


def _read_state(calendar_id):
    """Load state for one calendar; primary keeps the original call shape."""
    return _load_state() if _is_primary(calendar_id) else _load_state(calendar_id)


def _write_state(state, calendar_id):
    return _save_state(state) if _is_primary(calendar_id) else _save_state(state, calendar_id)


@contextmanager
def _guarded_writes(state, counters, calendar_id=DEFAULT_CALENDAR_ID):
    """Save local state after the writes; report clearly when remote writes and local state disagree."""
    try:
        yield
    except (MoodleError, OSError) as error:
        try:
            _write_state(state, calendar_id)  # keep the event IDs written before the failure
        except OSError:
            pass
        raise CalendarWriteIncomplete(_incomplete_payload(error, "calendar-write", counters)) from None
    try:
        _write_state(state, calendar_id)
    except OSError as error:
        raise CalendarWriteIncomplete(_incomplete_payload(error, "state-save", counters)) from None


def _safe_load_clic_cache(pin, now=None):
    try:
        return load_clic_cache(pin, now=now)
    except (OSError, ValueError, MoodleError):
        return None


def _announcement_dates(pin, deep, now):
    clic = _safe_load_clic_cache(pin, now=now)
    return extract_announcement_notices(deep.get("discussions", []), **({"clic_data": clic} if clic else {}))


def sync_timetable_to_google_calendar(
    *,
    calendar_id=None,
    dry_run=False,
    duration_minutes=120,
    term_end_date=None,
    now=None,
    accept_current=False,
):
    """Idempotently sync enrolled weekly CLIC classes to Google Calendar as recurring events.

    calendar_id: None uses the saved target (calendar.calendar_id, "primary" by default).
    accept_current: write nothing to Google Calendar; record the series that already exist there as the
    current state, so a run blocked by timetable_update_requires_review can continue."""
    _require_local_opt_in()
    calendar_id = resolve_calendar_id(calendar_id)
    now = int(time.time()) if now is None else now
    pin = load_pin()
    try:
        clic = load_clic_cache(pin, now=now)
    except (FileNotFoundError, ValueError):
        raise MoodleError("clic_cache_unavailable", "Local CLIC cache is unavailable; run clic-sync first.") from None
    snapshot = _read_snapshot(pin)
    courses_map = {}
    for c in snapshot.get("courses", []):
        c_code = course_code(c.get("name", "")).upper()
        if c_code:
            courses_map[c_code] = course_title(c.get("name", ""))
    start_dt = datetime.fromtimestamp(now, tz=MYT).date()
    state = _read_state(calendar_id)
    guessed_term_end = None
    if term_end_date is None and configured_term_end_date() is None:
        # No week 1 or teaching end configured: reuse the first guess so UNTIL does not move every day.
        term_end_date = _saved_term_end_date(state, start_dt)
        if term_end_date is None:
            term_end_date = guessed_term_end = default_term_end_date(start_dt)
    if term_end_date is None:
        term_end_date = configured_term_end_date()
    event_reminders = saved_event_reminders()
    plan_options = {"event_reminders": event_reminders} if event_reminders is not None else {}
    plan = build_timetable_plan(
        clic,
        courses_map=courses_map,
        start_date=start_dt,
        term_end_date=term_end_date,
        duration_minutes=duration_minutes,
        **plan_options,
    )
    if dry_run:
        return {
            "status": "dry_run",
            "calendar_id": calendar_id,
            "planned_classes": len(plan),
            "term_end_date": term_end_date.isoformat() if term_end_date else None,
            "event_reminders": event_reminders,
            "event_notifications": describe_event_reminders(event_reminders) + " (new class series only)",
            "events": [{k: ev[k] for k in ("sync_key", "summary", "start", "end", "rrule", "location", "color")} for ev in plan],
        }

    def remember_term_end():
        if guessed_term_end is not None:
            state[_TIMETABLE_META_KEY] = {"term_end_date": guessed_term_end.isoformat(), "saved_at": int(time.time())}

    existing, search_truncated = _existing_for_plan(calendar_id, plan, state)
    for ev in plan:
        key = ev["sync_key"]
        if key not in existing:
            legacy = _legacy_class_key(key)
            if legacy and legacy in existing:
                existing[key] = existing[legacy]
    if accept_current:
        accepted, missing = [], []
        for ev in plan:
            remote = existing.get(ev["sync_key"])
            if remote is None:
                missing.append({"sync_key": ev["sync_key"], "summary": ev["summary"]})
                continue
            state[ev["sync_key"]] = {
                "event_id": remote["id"],
                "fingerprint": ev["fingerprint"],
                "summary": ev["summary"],
                "synced_at": int(time.time()),
                "accepted": True,
            }
            accepted.append({"sync_key": ev["sync_key"], "event_id": remote["id"], "summary": ev["summary"]})
        remember_term_end()
        _write_state(state, calendar_id)
        return {
            "status": "ok",
            "calendar_id": calendar_id,
            "writes_performed": 0,
            "accepted_count": len(accepted),
            "not_in_calendar_count": len(missing),
            "accepted": accepted,
            "not_in_calendar": missing,
            "next_step": "Run .\\mmu.cmd calendar-sync -Timetable to create the classes not in the calendar yet." if missing else None,
        }

    _gate_or_raise(snapshot, pin)
    _scheduled_calendar_write_gate(calendar_id)
    needs_review = []
    for ev in plan:
        remote = existing.get(ev["sync_key"])
        local = state.get(ev["sync_key"])
        if remote is not None and not (
            local and local.get("event_id") == remote["id"] and local.get("fingerprint") == ev["fingerprint"]
        ):
            needs_review.append({"sync_key": ev["sync_key"], "summary": ev.get("summary")})
    if needs_review:
        # Checked before any write: a recurring series is never half-updated.
        raise CalendarWriteBlocked({
            "status": "blocked",
            "error": "timetable_update_requires_review",
            "reason": "timetable_update_requires_review",
            "writes_performed": 0,
            "review_required": needs_review,
            "hint": _TIMETABLE_REVIEW_HINT,
        })
    if any(ev["sync_key"] not in existing for ev in plan):
        _raise_if_reminders_unsupported(plan, existing)
    created, updated, skipped = [], [], []
    with _guarded_writes(state, (created, updated, skipped), calendar_id):
        remember_term_end()
        for ev in plan:
            key = ev["sync_key"]
            remote = existing.get(key)
            if remote is not None:
                skipped.append({"sync_key": key, "event_id": remote["id"], "summary": ev["summary"]})
                continue
            event_id = existing.provider.create_recurring_event(calendar_id, ev)["id"]
            state[key] = {
                "event_id": event_id,
                "fingerprint": ev["fingerprint"],
                "summary": ev["summary"],
                "synced_at": int(time.time()),
            }
            created.append({"sync_key": key, "event_id": event_id, "summary": ev["summary"]})
    return {
        "status": "ok",
        "calendar_id": calendar_id,
        "created_count": len(created),
        "updated_count": len(updated),
        "skipped_count": len(skipped),
        "remote_search_truncated": search_truncated,
        "created": created,
        "updated": updated,
        "skipped": skipped,
    }


def _iso_to_dt(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _detect_time_change(ev, local, remote):
    """Return a structured time-change record when a primary event's date/time moved."""
    key = ev.get("sync_key", "")
    if key.startswith(("remind-", "notice-remind-")):
        return None
    field = "end" if ev.get("kind") == "due" else "start"
    old_val = (local or {}).get(field)
    if not old_val and isinstance(remote, dict):
        old_val = (remote.get(field) or {}).get("dateTime")
    new_val = ev.get(field)
    if not old_val or not new_val or old_val == new_val:
        return None
    old_dt = _iso_to_dt(old_val)
    new_dt = _iso_to_dt(new_val)
    if old_dt is None or new_dt is None or old_dt == new_dt:
        return None
    delta_minutes = int(round((new_dt - old_dt).total_seconds() / 60))
    if delta_minutes == 0:
        return None
    old_local = old_dt.astimezone(MYT)
    new_local = new_dt.astimezone(MYT)
    clean_summary = ev.get("summary", "")
    for prefix in ("[MMU DUE] ", "[MMU 已交] ", "[MMU SUBMITTED] ", "[MMU 考试/测验] ", "[MMU EXAM/TEST] ", "[MMU 课程变动] ", "[MMU CLASS CHANGE] "):
        if clean_summary.startswith(prefix):
            clean_summary = clean_summary[len(prefix):]
            break
    return {
        "sync_key": key,
        "kind": ev.get("kind"),
        "summary": clean_summary,
        "old_time": old_val,
        "new_time": new_val,
        "old_label": old_local.strftime("%m/%d %H:%M"),
        "new_label": new_local.strftime("%m/%d %H:%M"),
        "direction": "earlier" if delta_minutes < 0 else "later",
        "delta_minutes": abs(delta_minutes),
        "delta_days": round(abs(delta_minutes) / 1440, 1),
    }


def _with_time_change_note(ev, change, *, now_ts):
    if not change:
        return ev
    today = datetime.fromtimestamp(now_ts, tz=MYT).strftime("%Y-%m-%d")
    note = (
        f"Rescheduled: {change['old_label']} -> {change['new_label']} (synced {today})"
        if calendar_language() == "en"
        else f"时间已更新：{change['old_label']} → {change['new_label']}（同步于 {today}）"
    )
    desc = ev.get("description") or ""
    updated_desc = f"{desc}\n{note}" if desc else note
    return {**ev, "description": updated_desc}


def sync_to_google_calendar(*, calendar_id=None, dry_run=False, now=None, expected_preview_hash=None):
    """calendar_id: None uses the saved target (calendar.calendar_id, "primary" by default)."""
    _require_local_opt_in()
    calendar_id = resolve_calendar_id(calendar_id)
    reminder_profile = resolve_reminder_profile()
    pin = load_pin()
    items, deep, snapshot = collect_deadlines(pin, now=now)
    parsed_notices = _announcement_dates(pin, deep, now)
    outlook_loaded = load_outlook_notices(pin, snapshot=snapshot, deep=deep, now=now, return_review=True)
    if isinstance(outlook_loaded, tuple):
        outlook_notices, outlook_review = outlook_loaded
    else:
        outlook_notices, outlook_review = outlook_loaded, []
    syllabus_notices, syllabus_undated = load_syllabus_notices(
        pin, week1_monday=parsed_notices["week1_monday"], snapshot=snapshot
    )
    notices = merge_notices(parsed_notices["notices"], syllabus_notices, outlook_notices=outlook_notices)
    undated = parsed_notices.get("undated", []) + syllabus_undated
    plan_options = {"notices": notices, "now": now}
    if reminder_profile != "active":
        plan_options["reminder_profile"] = reminder_profile
    event_reminders = saved_event_reminders()
    if event_reminders is not None:
        plan_options["event_reminders"] = event_reminders
    plan = build_calendar_plan(items, **plan_options)
    ambiguous = (
        any(notice.get("review_required") for notice in notices)
        or any(item.get("reason") == "ambiguous_reschedule" for item in undated)
    )
    if dry_run:
        preview = {
            "status": "dry_run",
            "calendar_id": calendar_id,
            "reminder_profile": reminder_profile,
            "event_reminders": event_reminders,
            "event_notifications": describe_event_reminders(event_reminders),
            "week1_monday": parsed_notices["week1_monday"],
            "week1_estimated": parsed_notices.get("week1_estimated", False),
            "deadlines_found": len(items),
            "notices_found": len(notices),
            "planned_events": len(plan),
            "outlook_events": sum(1 for n in outlook_notices if n in notices),
            "outlook_review_candidates": outlook_review,
            "syllabus_events": sum(1 for n in syllabus_notices if n in notices),
            "undated_items": [{k: u.get(k) for k in ("course_name", "title", "source", "reason")} for u in undated],
            "unparsed_high_signal": parsed_notices.get("unparsed_high_signal", []),
            "writes_performed": 0,
            "review_required": ambiguous,
            "events": [{k: ev[k] for k in ("sync_key", "kind", "summary", "start", "end", "color")} for ev in plan],
        }
        reason = write_gate(snapshot, pin)
        preview["write_gate"] = {"status": "blocked", "reason": reason, "hint": _GATE_HINTS[reason]} if reason else {"status": "open"}
        if ambiguous:
            preview["write_gate"] = {
                "status": "blocked",
                "reason": "ambiguous_correction",
                "hint": "Review the original announcements and calendar before syncing.",
            }
        try:
            # Read-only search: a preview never creates or updates events.
            state = _read_state(calendar_id)
            existing, truncated = _existing_for_plan(calendar_id, plan, state)
            preview["remote_search_truncated"] = truncated
            actions = classify_plan(plan, existing, state)
        except MoodleError as exc:
            preview["remote_comparison"] = {"status": "unavailable", "error": exc.code}
            preview["preview_hash"] = _preview_hash(calendar_id, plan)
            return preview
        if _reminders_provider_blocked(plan, existing) and preview["write_gate"].get("status") == "open":
            preview["write_gate"] = {
                "status": "blocked",
                "reason": "event_reminders_unsupported_provider",
                "hint": _REMINDERS_PROVIDER_HINT,
            }
        by_key = {ev["sync_key"]: action for action, ev in actions}
        for event in preview["events"]:
            event["action"] = by_key[event["sync_key"]]
        preview["remote_comparison"] = {
            "status": "ok",
            **{f"would_{name}": sum(1 for action, _ in actions if action == name) for name in ("create", "update", "skip")},
        }
        preview["preview_hash"] = _preview_hash(calendar_id, plan, by_key)
        return preview

    _scheduled_calendar_write_gate(calendar_id)

    if ambiguous:
        raise CalendarWriteBlocked({
            "status": "blocked",
            "error": "calendar_write_blocked",
            "reason": "ambiguous_correction",
            "writes_performed": 0,
            "hint": "Review the original announcements and calendar before syncing.",
        })
    _gate_or_raise(snapshot, pin)
    state = _read_state(calendar_id)
    existing, search_truncated = _existing_for_plan(calendar_id, plan, state)
    _raise_if_reminders_unsupported(plan, existing)
    if expected_preview_hash:
        actions = classify_plan(plan, existing, state)
        by_key = {ev["sync_key"]: action for action, ev in actions}
        if _preview_hash(calendar_id, plan, by_key) != expected_preview_hash:
            raise CalendarWriteBlocked({
                "status": "blocked",
                "error": "calendar_write_blocked",
                "reason": "preview_changed",
                "writes_performed": 0,
                "hint": "The calendar plan changed after preview. Re-run .\\mmu.cmd calendar-sync to review the latest changes.",
            })
    created, updated, skipped, time_changes = [], [], [], []
    sync_now = int(time.time()) if now is None else int(now)
    with _guarded_writes(state, (created, updated, skipped), calendar_id):
        for ev in plan:
            key = ev["sync_key"]
            remote = existing.get(key)
            local = state.get(key)
            if remote is not None:
                remote_id = remote["id"]
                if local and local.get("event_id") == remote_id and local.get("fingerprint") == ev["fingerprint"]:
                    skipped.append({"sync_key": key, "event_id": remote_id, "summary": ev["summary"]})
                    continue
                change = _detect_time_change(ev, local, remote)
                ev_to_write = _with_time_change_note(ev, change, now_ts=sync_now)
                existing.provider.update_event(calendar_id, remote_id, ev_to_write)
                state[key] = {
                    "event_id": remote_id,
                    "fingerprint": ev["fingerprint"],
                    "summary": ev["summary"],
                    "start": ev["start"],
                    "end": ev["end"],
                    "link": remote.get("htmlLink"),
                    "synced_at": sync_now,
                }
                row = {"sync_key": key, "event_id": remote_id, "summary": ev["summary"], "link": remote.get("htmlLink")}
                if change:
                    row["old_time"] = change["old_time"]
                    row["new_time"] = change["new_time"]
                    row["direction"] = change["direction"]
                    time_changes.append(change)
                updated.append(row)
            else:
                row = existing.provider.create_event(calendar_id, ev)
                event_id, link = row["id"], row.get("htmlLink")
                state[key] = {
                    "event_id": event_id,
                    "fingerprint": ev["fingerprint"],
                    "summary": ev["summary"],
                    "start": ev["start"],
                    "end": ev["end"],
                    "link": link,
                    "synced_at": sync_now,
                }
                created.append({"sync_key": key, "event_id": event_id, "summary": ev["summary"], "link": link})
    time_changes.sort(key=lambda c: (0 if c["direction"] == "earlier" else 1, c["new_time"]))
    return {
        "status": "ok",
        "calendar_id": calendar_id,
        "week1_monday": parsed_notices["week1_monday"],
        "deadlines_found": len(items),
        "notices_found": len(notices),
        "undated_count": len(undated),
        "created_count": len(created),
        "updated_count": len(updated),
        "skipped_count": len(skipped),
        "time_changes_count": len(time_changes),
        "remote_search_truncated": search_truncated,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "time_changes": time_changes,
    }


def weekly_digest(*, days=14, now=None, pin=None):
    _require_local_opt_in()
    now = int(time.time()) if now is None else now
    pin = load_pin() if pin is None else pin
    items, deep, snapshot = collect_deadlines(pin, now=now)
    since = now - days * 86400
    recent_discussions = []
    flagged_discussions = []
    for d in deep.get("discussions", []):
        ts = d.get("modified_at") or d.get("created_at") or 0
        if ts >= since or d.get("pinned"):
            text = f"{d.get('title', '')}\n{d.get('body_markdown', '')}"
            is_alert = bool(_ALERT_RE.search(text))
            entry = {
                "course_code": course_code(d.get("course_name", "")),
                "course_name": d.get("course_name"),
                "forum_name": d.get("forum_name"),
                "title": d.get("title"),
                "author": d.get("author"),
                "date_local": datetime.fromtimestamp(ts, tz=MYT).strftime("%Y-%m-%d %H:%M") if ts else None,
                "action_flagged": is_alert,
                "excerpt": (d.get("body_markdown") or "")[:300],
                "source_url": d.get("source_url"),
            }
            recent_discussions.append(entry)
            if is_alert:
                flagged_discussions.append(entry)

    upcoming = []
    for item in items:
        if item["due_epoch"] < now - 86400:
            continue
        due_dt = datetime.fromtimestamp(item["due_epoch"], tz=MYT)
        days_left = round((item["due_epoch"] - now) / 86400, 1)
        upcoming.append({
            "course_code": course_code(item["course_name"]),
            "course_name": item["course_name"],
            "title": item["title"],
            "module": item["module"],
            "due_local": due_dt.strftime("%Y-%m-%d %H:%M"),
            "days_left": days_left,
            "submission_status": item.get("submission_status"),
            "source_url": item["source_url"],
        })

    parsed_notices = _announcement_dates(pin, deep, now)
    outlook_loaded = load_outlook_notices(pin, snapshot=snapshot, deep=deep, now=now, return_review=True)
    if isinstance(outlook_loaded, tuple):
        outlook_notices, outlook_review = outlook_loaded
    else:
        outlook_notices, outlook_review = outlook_loaded, []
    merged_digest_notices = merge_notices(parsed_notices["notices"], [], outlook_notices=outlook_notices)
    upcoming_notices = [
        {
            "course_code": course_code(n.get("course_name", "")),
            "course_name": n.get("course_name"),
            "category": n.get("category"),
            "source": n.get("source", "announcement"),
            "title": n.get("title"),
            "event_date": n.get("event_date"),
            "start_local": datetime.fromtimestamp(n["start_epoch"], tz=MYT).strftime("%Y-%m-%d %H:%M"),
            "end_local": datetime.fromtimestamp(n["end_epoch"], tz=MYT).strftime("%Y-%m-%d %H:%M"),
            "week_num": n.get("week_num"),
            "source_title": n.get("source_title"),
            "source_url": n.get("source_url"),
        }
        for n in merged_digest_notices
        if n["end_epoch"] >= now - 86400
    ]

    return {
        "status": "ok",
        "generated_at": datetime.fromtimestamp(now, tz=MYT).isoformat(timespec="seconds"),
        "snapshot_synced_at": snapshot.get("synced_at"),
        "deep_synced_at": deep.get("synced_at"),
        "week1_monday": parsed_notices["week1_monday"],
        "active_courses": len(deep.get("active_course_ids", [])),
        "upcoming_deadlines": upcoming,
        "upcoming_announcement_notices": upcoming_notices,
        "outlook_review_candidates": outlook_review,
        "recent_announcements_days": days,
        "recent_announcements_count": len(recent_discussions),
        "action_flagged_announcements_count": len(flagged_discussions),
        "recent_announcements": recent_discussions,
    }


def _interactive_calendar_sync(calendar_id=None):
    import sys
    from .ego_runtime import load_user_preferences, save_user_preferences

    calendar_id = resolve_calendar_id(calendar_id)
    preview = sync_to_google_calendar(calendar_id=calendar_id, dry_run=True)
    comp = preview.get("remote_comparison") or {}
    if comp.get("status") != "ok" and comp.get("error") in _NOT_CONNECTED_CODES:
        # One command for the person: connect first, then continue with the same sync.
        from .gcal_auth import connect
        connect(interactive=True)
        print("Google Calendar connected.\n", file=sys.stderr)
        preview = sync_to_google_calendar(calendar_id=calendar_id, dry_run=True)
        comp = preview.get("remote_comparison") or {}
    if (
        preview.get("review_required")
        or preview.get("write_gate", {}).get("status") == "blocked"
        or comp.get("status") != "ok"
        or preview.get("remote_search_truncated")
    ):
        gate = preview.get("write_gate") or {}
        reason = gate.get("reason") or comp.get("error") or "preview_incomplete"
        raise CalendarWriteBlocked({
            "status": "blocked",
            "error": "calendar_write_blocked",
            "reason": reason,
            "writes_performed": 0,
            "hint": gate.get("hint") or "Fix the problem above, then run .\\mmu.cmd calendar-sync again.",
        })

    prefs = load_user_preferences()
    cal_prefs = dict(prefs.get("calendar") or {})
    # Consent is recorded only for the saved target, never for a one-off -CalendarId override.
    is_saved_target = calendar_id == (normalize_calendar_id(cal_prefs.get("calendar_id")) or DEFAULT_CALENDAR_ID)
    create_n = comp.get("would_create", 0)
    update_n = comp.get("would_update", 0)
    skip_n = comp.get("would_skip", 0)
    if create_n or update_n:
        print(f"\nGoogle Calendar changes ({calendar_id}): {create_n} new, {update_n} changed, {skip_n} unchanged\n", file=sys.stderr)
        if preview.get("event_reminders") is not None:
            print(f"  Notifications on each event: {preview.get('event_notifications')}\n", file=sys.stderr)
        for event in preview.get("events", []):
            if event.get("action") in {"create", "update"}:
                verb = "New" if event["action"] == "create" else "Changed"
                when = str(event.get("start") or "")[5:16].replace("-", "/").replace("T", " ")
                print(f"  {verb:<8}{when:<12} {event.get('summary', '')}", file=sys.stderr)
        print("", file=sys.stderr)
        try:
            ans = input("Write these to Google Calendar? [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return {"status": "cancelled", "writes_performed": 0}
        if ans not in {"y", "yes"}:
            return {"status": "cancelled", "writes_performed": 0}
        res = sync_to_google_calendar(
            calendar_id=calendar_id,
            dry_run=False,
            expected_preview_hash=preview.get("preview_hash"),
        )
    else:
        res = {"status": "up_to_date", "writes_performed": 0, "skipped_count": skip_n}

    if res.get("status") in {"ok", "up_to_date"} and is_saved_target and not cal_prefs.get("auto_write_authorized", False):
        cal_prefs["manual_write_confirmed"] = True
        preset = os.getenv("MMU_CALENDAR_AUTO_ANSWER", "").strip().lower()
        if preset in {"y", "yes", "n", "no"}:
            # setup.ps1 already asked this question; do not ask it twice.
            auto_ans = preset
        else:
            print(
                "\nAlso update Google Calendar automatically after each background sync? [y/N] ",
                end="",
                file=sys.stderr,
                flush=True,
            )
            try:
                auto_ans = input().strip().lower()
            except (EOFError, KeyboardInterrupt):
                auto_ans = "n"
        if auto_ans in {"y", "yes"}:
            cal_prefs["enabled"] = True
            cal_prefs["auto_write_authorized"] = True
            cal_prefs["legacy_paused"] = False
            res["auto_write_authorized"] = True
        prefs["calendar"] = cal_prefs
        save_user_preferences(prefs)
    return res


def main():
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sync", "digest", "timetable"))
    parser.add_argument(
        "--calendar-id",
        default=None,
        help="Google Calendar ID for this run; default is the saved target (configure -CalendarId), else primary",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--duration-minutes", type=int, default=120)
    parser.add_argument("--term-end-date", default=None)
    parser.add_argument(
        "--accept-current",
        action="store_true",
        help="timetable only: record the class series already in Google Calendar as current; writes nothing to the calendar",
    )
    parser.add_argument("--json", action="store_true", help="digest only: print raw JSON")
    args = parser.parse_args()
    if args.accept_current and (args.action != "timetable" or args.dry_run):
        parser.error("--accept-current applies only to timetable, without --dry-run")
    try:
        if args.action == "sync":
            _require_local_opt_in()
            if not args.dry_run and os.getenv("MMU_SCHEDULED_RUN") != "1":
                if not (sys.stdin.isatty() and sys.stderr.isatty()):
                    raise CalendarWriteBlocked({
                        "status": "blocked",
                        "error": "calendar_write_blocked",
                        "reason": "interactive_confirmation_required",
                        "writes_performed": 0,
                    })
                res = _interactive_calendar_sync(args.calendar_id)
            else:
                res = sync_to_google_calendar(calendar_id=args.calendar_id, dry_run=args.dry_run)
        elif args.action == "timetable":
            end_d = date.fromisoformat(args.term_end_date) if args.term_end_date else None
            res = sync_timetable_to_google_calendar(
                calendar_id=args.calendar_id,
                dry_run=args.dry_run,
                duration_minutes=args.duration_minutes,
                term_end_date=end_d,
                accept_current=args.accept_current,
            )
        else:
            res = weekly_digest(days=args.days)
            if not args.json and res.get("status") == "ok":
                print(_format_weekly_digest_text(res))
                return
        emit(res)
        if res.get("status") not in {"ok", "dry_run", "cancelled", "up_to_date"}:
            raise SystemExit(1)
    except CalendarSyncStopped as exc:
        emit(exc.payload)
        raise SystemExit(1) from None
    except (MoodleError, OSError, ValueError) as exc:
        emit(failure(exc, step=f"calendar-{args.action}"))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
