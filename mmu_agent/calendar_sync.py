"""Idempotent MMU eBwise -> Google Calendar sync & weekly academic digest."""
import argparse
import hashlib
import html as html_mod
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .account_identity import load_pin
from .announcement_parser import extract_announcement_notices
from .announcements_store import load_deep_cache
from .client import ORIGIN, MoodleError
from .ego_runtime import runtime_dir
from .snapshot_backend import _require_local_opt_in
from .snapshot_store import _read_snapshot

MYT = timezone(timedelta(hours=8))
_PROJECT_RE = re.compile(r"\b(project|capstone|fyp|thesis|proposal|final\s+report)\b", re.IGNORECASE)
_ALERT_RE = re.compile(
    r"\b(due|deadline|submit|submission|assignment|project|quiz|test|midterm|exam|final|presentation|demo|viva|postpone|cancel|replacement|reschedule)\b",
    re.IGNORECASE,
)
_SYNC_KEY_RE = re.compile(r"\[MMU-SYNC-KEY:\s*([^\]]+)\]")


_CODE_PREFIX_RE = re.compile(r"^[A-Za-z]{1,6}\s*[A-Za-z0-9]{2,8}$")
_ACRONYMS = {"AI", "ML", "FYP", "IT", "HCI", "SQL", "UI", "UX", "OS", "OOP", "DBMS", "NLP", "MMU", "MPU", "SDA", "SE", "CS", "DS", "II", "III", "IV"}
_SMALL_WORDS = {"and", "of", "in", "to", "for", "with", "on", "at", "by", "the", "a", "an"}


def course_code(name):
    if not isinstance(name, str) or not name.strip():
        return "MMU"
    text = html_mod.unescape(name).strip()
    head = text.split("-", 1)[0].strip()
    return head if 2 <= len(head) <= 16 else text[:16]


def _format_title_text(text):
    if not text.isupper():
        return text
    if len(text) <= 4 and " " not in text:
        return text
    words = text.split()
    out = []
    for idx, word in enumerate(words):
        bare = word.strip("()[]/:,&-")
        if bare in _ACRONYMS:
            out.append(word)
        elif idx > 0 and word.lower() in _SMALL_WORDS:
            out.append(word.lower())
        else:
            out.append(word.capitalize())
    return " ".join(out)


def course_title(name):
    if not isinstance(name, str) or not name.strip():
        return "MMU"
    text = html_mod.unescape(name).strip()
    if "-" in text:
        head, tail = text.split("-", 1)
        head_s, tail_s = head.strip(), tail.strip()
        if tail_s and _CODE_PREFIX_RE.match(head_s):
            return _format_title_text(tail_s)
    return _format_title_text(text)


def _rfc3339(dt):
    return dt.astimezone(MYT).isoformat(timespec="seconds")


def _reminder_offsets(title, module):
    if _PROJECT_RE.search(title or ""):
        return [14, 7, 3, 1]
    return [7, 3, 1]


def collect_deadlines(pin, *, now=None):
    """Merge snapshot calendar events and deep-synced activities (assignments/quizzes) with due dates."""
    now = int(time.time()) if now is None else now
    snapshot = _read_snapshot(pin)
    courses = {c["id"]: html_mod.unescape(c["name"]) for c in snapshot.get("courses", [])}
    try:
        deep = load_deep_cache(pin, now=now)
    except (FileNotFoundError, ValueError):
        deep = {"activities": [], "discussions": [], "forums": []}

    items = []
    matched_events = set()
    events = snapshot.get("events", [])

    # 1. Start with rich deep-synced activities that have a due date
    for act in deep.get("activities", []):
        epoch = act.get("due_at_epoch")
        if not isinstance(epoch, int) or epoch <= 0:
            continue
        for ev in events:
            if ev["course_id"] == act["course_id"] and ev["time"] == epoch:
                matched_events.add(ev["id"])
        items.append({
            "source_id": act["source_id"],
            "course_id": act["course_id"],
            "course_name": act.get("course_name") or courses.get(act["course_id"], f"Course {act['course_id']}"),
            "title": html_mod.unescape(act["name"]),
            "module": act.get("module", "assign"),
            "due_epoch": epoch,
            "source_url": act["source_url"],
            "submission_status": act.get("submission_status"),
            "description": (act.get("description_markdown") or "")[:600],
            "attachments": act.get("attachments") or [],
        })

    # 2. Add any remaining snapshot calendar events not already covered by deep activities
    for ev in events:
        if ev["id"] in matched_events:
            continue
        title = html_mod.unescape(ev["name"])
        clean_title = re.sub(r"\s+is\s+due$", "", title, flags=re.IGNORECASE).strip() or title
        items.append({
            "source_id": f"moodle:calendar:event:{ev['id']}",
            "course_id": ev["course_id"],
            "course_name": courses.get(ev["course_id"], f"Course {ev['course_id']}"),
            "title": clean_title,
            "module": "event",
            "due_epoch": ev["time"],
            "source_url": f"{ORIGIN}/calendar/view.php?view=upcoming",
            "submission_status": None,
            "description": "",
            "attachments": [],
        })

    items.sort(key=lambda x: (x["due_epoch"], x["source_id"]))
    return items, deep, snapshot


def _notice_overlaps_deadline(notice, items):
    """Avoid duplicating an explicit Moodle assignment/quiz deadline already in items."""
    if notice.get("category") != "assessment":
        return False
    n_course = notice.get("course_id")
    n_epoch = notice.get("start_epoch", 0)
    n_words = set(re.findall(r"[a-z0-9]+", (notice.get("title") or "").lower()))
    for item in items:
        if item.get("course_id") != n_course:
            continue
        if abs(item.get("due_epoch", 0) - n_epoch) > 86400:
            continue
        i_words = set(re.findall(r"[a-z0-9]+", (item.get("title") or "").lower()))
        if n_words & i_words:
            return True
    return False


def build_calendar_plan(items, *, notices=None, now=None, include_past_hours=24):
    """Build deterministic due + announcement-notice + advance-planning Google Calendar events (Asia/Kuala_Lumpur)."""
    now = int(time.time()) if now is None else now
    cutoff = now - include_past_hours * 3600
    planned = []

    for item in items:
        due_epoch = item["due_epoch"]
        if due_epoch < cutoff:
            continue
        title_label = course_title(item["course_name"])
        due_dt = datetime.fromtimestamp(due_epoch, tz=MYT)
        due_label = due_dt.strftime("%m/%d %H:%M")
        submitted = isinstance(item.get("submission_status"), str) and "submitted for grading" in item["submission_status"].lower()

        # Due event (30-min block ending at due time, Tomato red = 11)
        due_start = due_dt - timedelta(minutes=30)
        due_key = f"due:{item['source_id']}"
        prefix = "[MMU 已交]" if submitted else "[MMU DUE]"
        desc_lines = [
            f"课程: {item['course_name']}",
            f"任务: {item['title']}",
            f"截止时间: {due_dt.strftime('%Y-%m-%d %H:%M')} (MYT)",
        ]
        if item.get("submission_status"):
            desc_lines.append(f"提交状态: {item['submission_status']}")
        desc_lines.append(f"eBwise 链接: {item['source_url']}")
        if item.get("attachments"):
            names = ", ".join(a.get("label", "attachment") for a in item["attachments"][:5])
            desc_lines.append(f"附件: {names}")
        if item.get("description"):
            desc_lines.extend(["", "要求摘要:", item["description"].strip()])
        desc_lines.extend(["", f"[MMU-SYNC-KEY: {due_key}]"])
        due_desc = "\n".join(desc_lines)
        planned.append({
            "sync_key": due_key,
            "kind": "due",
            "summary": f"{prefix} {title_label} - {item['title']}",
            "start": _rfc3339(due_start),
            "end": _rfc3339(due_dt),
            "color": "10" if submitted else "11",
            "description": due_desc,
            "source_url": item["source_url"],
        })

        # Advance planning reminders (skip if already submitted for grading)
        if submitted:
            continue
        for days in _reminder_offsets(item["title"], item.get("module")):
            rem_day = (due_dt - timedelta(days=days)).date()
            rem_start = datetime(rem_day.year, rem_day.month, rem_day.day, 9, 0, tzinfo=MYT)
            rem_end = rem_start + timedelta(minutes=30)
            if int(rem_end.timestamp()) < now:
                continue
            rem_key = f"remind-{days}d:{item['source_id']}"
            tag = "[MMU 明天截止]" if days == 1 else f"[MMU 提前{days}天]"
            rem_desc = "\n".join([
                f"提前规划提醒：距离 {item['title']} 截止还有 {days} 天！",
                f"课程: {item['course_name']}",
                f"截止时间: {due_dt.strftime('%Y-%m-%d %H:%M')} (MYT)",
                f"eBwise 链接: {item['source_url']}",
                "",
                f"[MMU-SYNC-KEY: {rem_key}]",
            ])
            planned.append({
                "sync_key": rem_key,
                "kind": f"remind-{days}d",
                "summary": f"{tag} {title_label} - {item['title']} (截止 {due_label})",
                "start": _rfc3339(rem_start),
                "end": _rfc3339(rem_end),
                "color": "6" if days <= 3 else "5",
                "description": rem_desc,
                "source_url": item["source_url"],
            })

    # 2. Announcement-extracted notices (quizzes/exams, blended learning weeks, class changes)
    for notice in notices or []:
        if _notice_overlaps_deadline(notice, items):
            continue
        start_epoch = notice.get("start_epoch")
        end_epoch = notice.get("end_epoch")
        if not isinstance(start_epoch, int) or not isinstance(end_epoch, int) or end_epoch < cutoff:
            continue
        title_label = course_title(notice.get("course_name", ""))
        cat = notice.get("category", "assessment")
        disc_id = notice.get("discussion_id")
        slug = notice.get("slug", "notice")
        date_compact = (notice.get("event_date") or "").replace("-", "")
        start_dt = datetime.fromtimestamp(start_epoch, tz=MYT)
        end_dt = datetime.fromtimestamp(end_epoch, tz=MYT)
        ev_label = start_dt.strftime("%m/%d %H:%M")

        if cat == "blended_week":
            prefix, color = "[MMU 混合周]", "7"
        elif cat == "class_change":
            prefix, color = "[MMU 调课/网课]", "9"
        elif cat == "assessment_week":
            prefix, color = "[MMU 本周测验]", "11"
        else:
            prefix, color = "[MMU 考试/测验]", "11"

        main_key = f"notice:{disc_id}:{slug}:{date_compact}"
        desc_lines = [
            f"课程: {notice.get('course_name', '')}",
            f"来源公告: {notice.get('source_title', '')} ({notice.get('forum_name', 'Announcements')})",
            f"时间: {start_dt.strftime('%Y-%m-%d %H:%M')} - {end_dt.strftime('%H:%M')} (MYT)",
            f"eBwise 链接: {notice.get('source_url', '')}",
        ]
        if notice.get("excerpt"):
            desc_lines.extend(["", "公告摘录:", notice["excerpt"].strip()])
        desc_lines.extend(["", f"[MMU-SYNC-KEY: {main_key}]"])

        planned.append({
            "sync_key": main_key,
            "kind": f"notice-{cat}",
            "summary": f"{prefix} {title_label} - {notice['title']}",
            "start": _rfc3339(start_dt),
            "end": _rfc3339(end_dt),
            "color": color,
            "description": "\n".join(desc_lines),
            "source_url": notice.get("source_url", ""),
        })

        for days in notice.get("reminder_days") or []:
            rem_day = (start_dt - timedelta(days=days)).date()
            rem_start = datetime(rem_day.year, rem_day.month, rem_day.day, 9, 0, tzinfo=MYT)
            rem_end = rem_start + timedelta(minutes=30)
            if int(rem_end.timestamp()) < now:
                continue
            rem_key = f"notice-remind-{days}d:{disc_id}:{slug}:{date_compact}"
            if cat == "blended_week":
                tag, rem_color = "[MMU 明天混合周]", "7"
                lead = f"明天开始是 {title_label} {notice['title']}，记得查看分班讲师公告安排！"
                rem_summary = f"{tag} {title_label} - {notice['title']}"
            elif cat == "class_change":
                tag, rem_color = "[MMU 明天调课]", "9"
                lead = f"明天有课程变动：{notice['title']} ({ev_label})"
                rem_summary = f"{tag} {title_label} - {notice['title']} ({ev_label})"
            else:
                tag = "[MMU 明天考试/测验]" if days == 1 else f"[MMU 提前{days}天备考]"
                rem_color = "6" if days <= 3 else "5"
                lead = f"提前备考提醒：距离 {notice['title']} 还有 {days} 天！"
                rem_summary = f"{tag} {title_label} - {notice['title']} ({ev_label})"

            rem_desc = "\n".join([
                lead,
                f"课程: {notice.get('course_name', '')}",
                f"时间: {start_dt.strftime('%Y-%m-%d %H:%M')} - {end_dt.strftime('%H:%M')} (MYT)",
                f"eBwise 链接: {notice.get('source_url', '')}",
                "",
                f"[MMU-SYNC-KEY: {rem_key}]",
            ])
            planned.append({
                "sync_key": rem_key,
                "kind": f"notice-remind-{days}d",
                "summary": rem_summary,
                "start": _rfc3339(rem_start),
                "end": _rfc3339(rem_end),
                "color": rem_color,
                "description": rem_desc,
                "source_url": notice.get("source_url", ""),
            })

    for ev in planned:
        ev["fingerprint"] = hashlib.sha256(
            json.dumps({k: ev[k] for k in ("summary", "start", "end", "color", "description")}, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
    return planned


def _find_gcalendar():
    found = shutil.which("gcalendar")
    if found:
        return [found]
    fallback = Path.home() / ".gemini" / "config" / "plugins" / "gcalendar" / "skills" / "gcalendar" / "scripts" / "gcalendar.cmd"
    if fallback.is_file():
        return [str(fallback)]
    raise MoodleError("gcalendar_unavailable", "gcalendar CLI was not found on PATH.")


def _sanitize_for_cmd_shim(args):
    """Avoid Windows cmd.exe truncation on literal newlines and %var% expansion when calling .cmd shims."""
    cleaned = []
    for arg in args:
        text = str(arg).replace("\r\n", "\n").replace("\r", "\n")
        if "\n" in text:
            text = " · ".join(line.strip() for line in text.splitlines() if line.strip())
        text = text.replace("%", "％")
        cleaned.append(text)
    return cleaned


def _run_gcal(args):
    exe = _find_gcalendar()
    is_cmd = exe[0].lower().endswith((".cmd", ".bat"))
    final_args = _sanitize_for_cmd_shim(args) if is_cmd else [str(a) for a in args]
    cmd = exe + final_args
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45, check=False)
    if proc.returncode != 0:
        raise MoodleError("gcalendar_error", (proc.stderr or proc.stdout or "gcalendar command failed").strip()[:400])
    return proc.stdout


def _fetch_existing_mmu_events(calendar_id="primary"):
    raw = _run_gcal(["readonly", "search", "MMU-SYNC-KEY", "--cal", calendar_id, "--max", "250", "--json"])
    try:
        rows = json.loads(raw) if raw.strip() else []
    except json.JSONDecodeError:
        rows = []
    existing = {}
    if isinstance(rows, dict):
        rows = rows.get("items") or rows.get("events") or []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        desc = row.get("description") or ""
        m = _SYNC_KEY_RE.search(desc)
        if m:
            existing[m.group(1).strip()] = row
    return existing


def _state_path():
    return runtime_dir() / "calendar-sync-state.json"


def _load_state():
    path = _state_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(state):
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def sync_to_google_calendar(*, calendar_id="primary", dry_run=False, now=None):
    _require_local_opt_in()
    pin = load_pin()
    items, deep, _ = collect_deadlines(pin, now=now)
    parsed_notices = extract_announcement_notices(deep.get("discussions", []))
    notices = parsed_notices["notices"]
    plan = build_calendar_plan(items, notices=notices, now=now)
    if dry_run:
        return {
            "status": "dry_run",
            "calendar_id": calendar_id,
            "week1_monday": parsed_notices["week1_monday"],
            "deadlines_found": len(items),
            "notices_found": len(notices),
            "planned_events": len(plan),
            "events": [{k: ev[k] for k in ("sync_key", "kind", "summary", "start", "end", "color")} for ev in plan],
        }

    existing = _fetch_existing_mmu_events(calendar_id)
    state = _load_state()
    created, updated, skipped = [], [], []

    for ev in plan:
        key = ev["sync_key"]
        remote = existing.get(key)
        local = state.get(key)
        if remote is not None:
            remote_id = remote["id"]
            if local and local.get("event_id") == remote_id and local.get("fingerprint") == ev["fingerprint"]:
                skipped.append({"sync_key": key, "event_id": remote_id, "summary": ev["summary"]})
                continue
            _run_gcal([
                "mutate", "update", remote_id,
                "--cal", calendar_id,
                "--summary", ev["summary"],
                "--start", ev["start"],
                "--end", ev["end"],
                "--description", ev["description"],
                "--color", ev["color"],
                "--send-updates", "none",
            ])
            state[key] = {
                "event_id": remote_id,
                "fingerprint": ev["fingerprint"],
                "summary": ev["summary"],
                "start": ev["start"],
                "end": ev["end"],
                "link": remote.get("htmlLink"),
                "synced_at": int(time.time()),
            }
            updated.append({"sync_key": key, "event_id": remote_id, "summary": ev["summary"], "link": remote.get("htmlLink")})
        else:
            out = _run_gcal([
                "mutate", "create",
                "--cal", calendar_id,
                "--summary", ev["summary"],
                "--start", ev["start"],
                "--end", ev["end"],
                "--description", ev["description"],
                "--color", ev["color"],
                "--send-updates", "none",
                "--json",
            ])
            event_id = None
            link = None
            try:
                parsed = json.loads(out)
                event_id = parsed.get("id")
                link = parsed.get("htmlLink")
            except (json.JSONDecodeError, AttributeError):
                for line in out.splitlines():
                    if line.startswith("ID:"):
                        event_id = line.split(":", 1)[1].strip()
                    elif line.startswith("Link:"):
                        link = line.split(":", 1)[1].strip()
            state[key] = {
                "event_id": event_id,
                "fingerprint": ev["fingerprint"],
                "summary": ev["summary"],
                "start": ev["start"],
                "end": ev["end"],
                "link": link,
                "synced_at": int(time.time()),
            }
            created.append({"sync_key": key, "event_id": event_id, "summary": ev["summary"], "link": link})

    _save_state(state)
    return {
        "status": "ok",
        "calendar_id": calendar_id,
        "week1_monday": parsed_notices["week1_monday"],
        "deadlines_found": len(items),
        "notices_found": len(notices),
        "created_count": len(created),
        "updated_count": len(updated),
        "skipped_count": len(skipped),
        "created": created,
        "updated": updated,
        "skipped": skipped,
    }


def weekly_digest(*, days=14, now=None):
    _require_local_opt_in()
    now = int(time.time()) if now is None else now
    pin = load_pin()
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

    parsed_notices = extract_announcement_notices(deep.get("discussions", []))
    upcoming_notices = [
        {
            "course_code": course_code(n.get("course_name", "")),
            "course_name": n.get("course_name"),
            "category": n.get("category"),
            "title": n.get("title"),
            "event_date": n.get("event_date"),
            "start_local": datetime.fromtimestamp(n["start_epoch"], tz=MYT).strftime("%Y-%m-%d %H:%M"),
            "end_local": datetime.fromtimestamp(n["end_epoch"], tz=MYT).strftime("%Y-%m-%d %H:%M"),
            "week_num": n.get("week_num"),
            "source_title": n.get("source_title"),
            "source_url": n.get("source_url"),
        }
        for n in parsed_notices["notices"]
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
        "recent_announcements_days": days,
        "recent_announcements_count": len(recent_discussions),
        "action_flagged_announcements_count": len(flagged_discussions),
        "recent_announcements": recent_discussions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sync", "digest"))
    parser.add_argument("--calendar-id", default="primary")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--days", type=int, default=14)
    args = parser.parse_args()
    try:
        if args.action == "sync":
            res = sync_to_google_calendar(calendar_id=args.calendar_id, dry_run=args.dry_run)
        else:
            res = weekly_digest(days=args.days)
        print(json.dumps(res, ensure_ascii=False))
    except MoodleError as exc:
        print(json.dumps({"status": "unavailable", "error": exc.code, "message": exc.message}, ensure_ascii=False))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
