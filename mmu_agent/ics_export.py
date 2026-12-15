"""RFC 5545 (.ics) calendar exporter for MMU deadlines, notices, and CLIC timetable."""
import argparse
import hashlib
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

from .account_identity import load_pin
from .announcement_parser import extract_announcement_notices
from .calendar_sync import (
    MYT,
    build_calendar_plan,
    build_timetable_plan,
    collect_deadlines,
    course_code,
    course_title,
)
from .clic_store import load_clic_cache
from .client import MoodleError
from .ego_runtime import runtime_dir
from .snapshot_backend import _require_local_opt_in
from .local_fs import atomic_replace, emit, failure
from .outlook_calendar import load_outlook_notices
from .syllabus_calendar import load_syllabus_notices, merge_notices

_CRLF = "\r\n"
_MAX_OCTETS = 75


def escape_ics_text(text):
    value = str(text or "")
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = value.replace("\\", "\\\\")
    value = value.replace(";", r"\;")
    value = value.replace(",", r"\,")
    value = value.replace("\n", r"\n")
    return value


def fold_ics_line(line):
    raw = str(line)
    if len(raw.encode("utf-8")) <= _MAX_OCTETS:
        return raw
    parts = []
    current = []
    current_bytes = 0
    limit = _MAX_OCTETS
    for ch in raw:
        ch_bytes = len(ch.encode("utf-8"))
        if current and current_bytes + ch_bytes > limit:
            parts.append("".join(current))
            current = [ch]
            current_bytes = ch_bytes
            limit = _MAX_OCTETS - 1
        else:
            current.append(ch)
            current_bytes += ch_bytes
    if current:
        parts.append("".join(current))
    return (_CRLF + " ").join(parts)


def deterministic_uid(sync_key):
    digest = hashlib.sha256(str(sync_key).encode("utf-8")).hexdigest()[:24]
    return f"{digest}@mmu-academic-agent.local"


def _format_utc(value):
    if isinstance(value, int):
        dt = datetime.fromtimestamp(value, tz=timezone.utc)
    elif isinstance(value, datetime):
        dt = value.astimezone(timezone.utc)
    else:
        dt = datetime.fromisoformat(str(value)).astimezone(timezone.utc)
    return dt.strftime("%Y%m%dT%H%M%SZ")


def render_ics(events, *, calendar_name="MMU Academic", now=None):
    now_epoch = int(time.time()) if now is None else int(now)
    dtstamp = _format_utc(now_epoch)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//MMU Academic Agent//Academic Calendar 1.0//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_ics_text(calendar_name)}",
        "X-WR-TIMEZONE:Asia/Kuala_Lumpur",
    ]
    for ev in events:
        sync_key = ev.get("sync_key") or ev.get("summary") or "event"
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{deterministic_uid(sync_key)}",
            f"DTSTAMP:{dtstamp}",
            *((f"DTSTART;VALUE=DATE:{ev['all_day']['start'].replace('-', '')}",
               f"DTEND;VALUE=DATE:{ev['all_day']['end'].replace('-', '')}") if ev.get("all_day") else
              (f"DTSTART:{_format_utc(ev['start'])}", f"DTEND:{_format_utc(ev['end'])}")),
            f"SUMMARY:{escape_ics_text(ev.get('summary', 'MMU Event'))}",
        ])
        if ev.get("description"):
            lines.append(f"DESCRIPTION:{escape_ics_text(ev['description'])}")
        if ev.get("location"):
            lines.append(f"LOCATION:{escape_ics_text(ev['location'])}")
        if ev.get("source_url"):
            lines.append(f"URL:{ev['source_url']}")
        if ev.get("rrule"):
            rule = str(ev["rrule"]).strip()
            if rule.upper().startswith("RRULE:"):
                rule = rule[6:]
            lines.append(f"RRULE:{rule}")
        if ev.get("kind") in {"due", "notice-assessment", "notice-class_change", "class-recurring"}:
            lines.extend([
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{escape_ics_text(ev.get('summary', 'MMU Reminder'))}",
                "TRIGGER:-PT15M",
                "END:VALARM",
            ])
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return _CRLF.join(fold_ics_line(line) for line in lines) + _CRLF


def default_ics_path():
    return runtime_dir().parent / "exports" / "mmu-academic.ics"


def _courses_code_map(snapshot):
    mapping = {}
    for course in (snapshot or {}).get("courses", []):
        name = course.get("name")
        code = course_code(name).upper()
        title = course_title(name)
        if code and title:
            mapping[code] = title
    return mapping


def export_ics(*, scope="all", output_path=None, dry_run=False, duration_minutes=120, term_end_date=None, now=None):
    if scope not in {"all", "deadlines", "timetable"}:
        raise MoodleError("invalid_configuration", "scope must be one of: all, deadlines, timetable.")
    _require_local_opt_in()
    now_epoch = int(time.time()) if now is None else int(now)
    pin = load_pin()

    deadline_events = []
    timetable_events = []
    timetable_included = False
    snapshot = None

    if scope in {"all", "deadlines"}:
        items, deep, snapshot = collect_deadlines(pin, now=now_epoch)
        parsed_notices = extract_announcement_notices(deep.get("discussions", []))
        outlook_notices = load_outlook_notices(pin, snapshot=snapshot, deep=deep, now=now_epoch)
        syllabus_notices, _ = load_syllabus_notices(pin, week1_monday=parsed_notices["week1_monday"], snapshot=snapshot)
        notices = merge_notices(parsed_notices["notices"], syllabus_notices, outlook_notices=outlook_notices)
        deadline_events = build_calendar_plan(items, notices=notices, now=now_epoch)

    if scope in {"all", "timetable"}:
        try:
            clic_data = load_clic_cache(pin, now=now_epoch)
        except (FileNotFoundError, ValueError):
            if scope == "timetable":
                raise MoodleError("clic_cache_unavailable", "CLIC cache is missing or invalid; run clic-sync first.") from None
            clic_data = None
        if clic_data is not None:
            if snapshot is None:
                _, _, snapshot = collect_deadlines(pin, now=now_epoch)
            start_day = datetime.fromtimestamp(now_epoch, tz=MYT).date()
            timetable_events = build_timetable_plan(
                clic_data,
                courses_map=_courses_code_map(snapshot),
                start_date=start_day,
                term_end_date=term_end_date,
                duration_minutes=duration_minutes,
            )
            timetable_included = True

    combined = deadline_events + timetable_events
    ics_text = render_ics(combined, now=now_epoch)
    target = Path(output_path).expanduser() if output_path else default_ics_path()
    encoded = ics_text.encode("utf-8")

    summary = {
        "status": "dry_run" if dry_run else "ok",
        "scope": scope,
        "output_path": str(target),
        "events_count": len(combined),
        "deadlines_events": len(deadline_events),
        "timetable_events": len(timetable_events),
        "timetable_included": timetable_included,
        "bytes": len(encoded),
    }
    if dry_run:
        summary["events"] = [
            {k: ev[k] for k in ("sync_key", "kind", "summary", "start", "end") if k in ev}
            for ev in combined
        ]
        return summary

    if target.exists() and target.is_symlink():
        raise MoodleError("unsafe_output_path", "Refusing to write .ics to a symlink target.")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(encoded)
    atomic_replace(tmp, target)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("all", "deadlines", "timetable"), default="all")
    parser.add_argument("--output", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--duration-minutes", type=int, default=120)
    parser.add_argument("--term-end-date", default=None)
    args = parser.parse_args(argv)
    try:
        end_d = date.fromisoformat(args.term_end_date) if args.term_end_date else None
        res = export_ics(
            scope=args.scope,
            output_path=args.output,
            dry_run=args.dry_run,
            duration_minutes=args.duration_minutes,
            term_end_date=end_d,
        )
        emit(res)
        return 0
    except (MoodleError, OSError, ValueError) as exc:
        payload = failure(exc, step="export-ics")
        if isinstance(exc, ValueError) and payload["error"] == "unexpected_error":
            payload.update(error="invalid_configuration", message=str(exc))
        emit(payload)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
