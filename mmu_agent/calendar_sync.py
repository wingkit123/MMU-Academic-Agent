"""Idempotent MMU eBwise -> Google Calendar sync & weekly academic digest."""
import argparse
from contextlib import contextmanager
import hashlib
import html as html_mod
import json
import os
import re
import shutil
import subprocess
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import gcal_provider
from .account_identity import load_pin
from .announcement_parser import extract_announcement_notices, load_calendar_config
from .announcements_store import load_deep_cache
from .clic_store import load_clic_cache
from .client import ORIGIN, MoodleError
from .ego_runtime import (DEFAULT_CALENDAR_ID, REMINDER_PROFILES, describe_event_reminders, normalize_calendar_id,
                          normalize_reminder_profile, runtime_dir, saved_calendar_target, saved_event_reminders,
                          saved_reminder_profile)
from .snapshot_backend import _require_local_opt_in
from .snapshot_store import _read_snapshot
from .local_fs import atomic_replace, emit, failure
from .outlook_calendar import load_outlook_notices
from .syllabus_calendar import load_syllabus_notices, merge_notices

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


# Advance reminder days per profile. "active" is the original mapping; for assessment notices
# it keeps the parser's own days (None). Other profiles only keep days from their set, so a
# profile never adds a reminder a notice did not already have.
REMINDER_PROFILE_DAYS = {
    "active": {"regular": (7, 3, 1), "project": (14, 7, 3, 1), "assessment": None},
    "balanced": {"regular": (3, 1), "project": (7, 3, 1), "assessment": (7, 3, 1)},
    "quiet": {"regular": (1,), "project": (3, 1), "assessment": (3, 1)},
}
assert tuple(REMINDER_PROFILE_DAYS) == REMINDER_PROFILES


def resolve_reminder_profile(value=None):
    """An explicit profile must be valid; otherwise use the saved one ("active" by default)."""
    if value is None:
        return saved_reminder_profile()
    profile = normalize_reminder_profile(value)
    if profile is None:
        raise MoodleError("invalid_arguments", f"Unknown reminder profile. Choose one of: {', '.join(REMINDER_PROFILES)}.")
    return profile


def resolve_calendar_id(value=None):
    """An explicit calendar ID must be valid; otherwise use the saved target ("primary" by default)."""
    if value is None:
        return saved_calendar_target()
    calendar_id = normalize_calendar_id(value)
    if calendar_id is None:
        raise MoodleError("invalid_arguments", "Invalid Google Calendar ID. Copy it from Google Calendar > Settings > "
                                               "Integrate calendar > Calendar ID, or use primary.")
    return calendar_id


def _reminder_offsets(title, module, profile="active"):
    days = REMINDER_PROFILE_DAYS.get(profile) or REMINDER_PROFILE_DAYS["active"]
    if _PROJECT_RE.search(title or ""):
        return list(days["project"])
    return list(days["regular"])


def _notice_reminder_days(notice, profile="active"):
    days = list(notice.get("reminder_days") or [])
    if notice.get("category") in {"blended_week", "class_change"}:
        return days
    allowed = (REMINDER_PROFILE_DAYS.get(profile) or REMINDER_PROFILE_DAYS["active"])["assessment"]
    if allowed is None:
        return days
    return [d for d in days if d in allowed]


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
    n_words = re.findall(r"[a-z0-9]+", (notice.get("title") or "").lower())
    for item in items:
        if item.get("course_id") != n_course:
            continue
        if abs(item.get("due_epoch", 0) - n_epoch) > 86400:
            continue
        i_words = re.findall(r"[a-z0-9]+", (item.get("title") or "").lower())
        if n_words and n_words == i_words:
            return True
    return False


# Calendar text in the user's language: config "language" = "zh" (default) or "en".
# The zh strings must stay byte-identical: they are part of every saved fingerprint.
_TEXT = {
    "zh": {
        "submitted": "[MMU 已交]", "due": "[MMU DUE]",
        "course": "课程: {v}", "task": "任务: {v}", "due_at": "截止时间: {v} (MYT)",
        "submission": "提交状态: {v}", "link": "eBwise 链接: {v}", "attachments": "附件: {v}",
        "requirements": "要求摘要:",
        "due_tomorrow": "[MMU 明天截止]", "due_in_days": "[MMU 提前{d}天]",
        "due_reminder_lead": "提前规划提醒：距离 {title} 截止还有 {d} 天！",
        "due_suffix": " (截止 {v})",
        "blended": "[MMU 混合周]", "class_change": "[MMU 调课/网课]",
        "assessment_week": "[MMU 本周测验]", "assessment": "[MMU 考试/测验]",
        "source_syllabus": "来源: 课程大纲 {v}", "source_post": "来源公告: {title} ({forum})",
        "source_outlook": "来源: Outlook 邮件 — {v}", "link_outlook": "Outlook 链接: {v}",
        "date_only_line": "日期: {v}（时间未公布，请留意后续公告）",
        "week_line": "周次: {v}（具体日期未公布）",
        "time_line": "时间: {start} - {end} (MYT)",
        "weight": "占分: {v}", "superseded": "已按最新公告更新日期（旧公告的日期已作废）",
        "meeting": "线上会议链接: {v}", "excerpt": "公告摘录:", "time_tba": " (时间未公布)",
        "blended_tomorrow": "[MMU 明天混合周]",
        "blended_lead": "明天开始是 {course} {title}，记得查看分班讲师公告安排！",
        "change_tomorrow": "[MMU 明天调课]", "change_lead": "明天有课程变动：{title} ({when})",
        "exam_tomorrow": "[MMU 明天考试/测验]", "exam_in_days": "[MMU 提前{d}天备考]",
        "exam_lead": "提前备考提醒：距离 {title} 还有 {d} 天！",
        "class": "[MMU 课表]", "term": "学期: {v}", "class_type": "类型: {v}", "room": "地点: {v}",
        "repeats_until": "重复至: {v}",
    },
    "en": {
        "submitted": "[MMU Submitted]", "due": "[MMU DUE]",
        "course": "Course: {v}", "task": "Task: {v}", "due_at": "Due: {v} (MYT)",
        "submission": "Submission status: {v}", "link": "eBwise link: {v}", "attachments": "Attachments: {v}",
        "requirements": "Requirements summary:",
        "due_tomorrow": "[MMU Due tomorrow]", "due_in_days": "[MMU {d} days left]",
        "due_reminder_lead": "Planning reminder: {title} is due in {d} days.",
        "due_suffix": " (due {v})",
        "blended": "[MMU Blended week]", "class_change": "[MMU Class change/online]",
        "assessment_week": "[MMU Test this week]", "assessment": "[MMU Exam/Test]",
        "source_syllabus": "Source: syllabus {v}", "source_post": "Source announcement: {title} ({forum})",
        "source_outlook": "Source: Outlook email — {v}", "link_outlook": "Outlook link: {v}",
        "date_only_line": "Date: {v} (time not announced yet; watch for a later announcement)",
        "week_line": "Week: {v} (exact date not announced yet)",
        "time_line": "Time: {start} - {end} (MYT)",
        "weight": "Weight: {v}", "superseded": "Date updated from the latest announcement (the earlier date no longer applies)",
        "meeting": "Online meeting link: {v}", "excerpt": "Announcement excerpt:", "time_tba": " (time TBA)",
        "blended_tomorrow": "[MMU Blended week tomorrow]",
        "blended_lead": "{course} {title} starts tomorrow. Check your lecturer's announcement for your group's arrangement.",
        "change_tomorrow": "[MMU Class change tomorrow]", "change_lead": "Class change tomorrow: {title} ({when})",
        "exam_tomorrow": "[MMU Exam/Test tomorrow]", "exam_in_days": "[MMU {d} days to prepare]",
        "exam_lead": "Revision reminder: {title} is in {d} days.",
        "class": "[MMU Class]", "term": "Term: {v}", "class_type": "Type: {v}", "room": "Room: {v}",
        "repeats_until": "Repeats until: {v}",
    },
}


def system_language():
    """``zh`` when the Windows display language is Chinese, otherwise ``en``."""
    try:
        import ctypes
        import locale
        name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    except (AttributeError, OSError):
        import locale
        name = locale.getlocale()[0] or ""
    return "zh" if name.lower().startswith("zh") else "en"


def calendar_language(config=None):
    """Saved choice first. Unset: keep ``zh`` for anyone who already synced (it was the old
    default and is part of saved fingerprints), else follow the Windows display language."""
    cfg = load_calendar_config() if config is None else config
    lang = cfg.get("language") if isinstance(cfg, dict) else None
    if lang in _TEXT:
        return lang
    if _state_path().is_file():
        return "zh"
    return system_language()


def _translator(lang=None):
    table = _TEXT[lang if lang in _TEXT else calendar_language()]
    return lambda key, **kw: table[key].format(**kw)


def build_calendar_plan(items, *, notices=None, now=None, include_past_hours=24, lang=None, reminder_profile=None,
                        event_reminders=None):
    """Build deterministic due + announcement-notice + advance-planning Google Calendar events (Asia/Kuala_Lumpur).

    reminder_profile: active (default), balanced or quiet; None uses the saved preference.
    event_reminders: Google Calendar notifications put on every planned event ("default" or a minute list);
    None leaves them out, so events and their fingerprints stay exactly as before this setting existed."""
    t = _translator(lang)
    profile = resolve_reminder_profile(reminder_profile)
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
        prefix = t("submitted") if submitted else t("due")
        desc_lines = [
            t("course", v=item['course_name']),
            t("task", v=item['title']),
            t("due_at", v=due_dt.strftime('%Y-%m-%d %H:%M')),
        ]
        if item.get("submission_status"):
            desc_lines.append(t("submission", v=item['submission_status']))
        desc_lines.append(t("link", v=item['source_url']))
        if item.get("attachments"):
            names = ", ".join(a.get("label", "attachment") for a in item["attachments"][:5])
            desc_lines.append(t("attachments", v=names))
        if item.get("description"):
            desc_lines.extend(["", t("requirements"), item["description"].strip()])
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
        for days in _reminder_offsets(item["title"], item.get("module"), profile):
            rem_day = (due_dt - timedelta(days=days)).date()
            rem_start = datetime(rem_day.year, rem_day.month, rem_day.day, 9, 0, tzinfo=MYT)
            rem_end = rem_start + timedelta(minutes=30)
            if int(rem_end.timestamp()) < now:
                continue
            rem_key = f"remind-{days}d:{item['source_id']}"
            tag = t("due_tomorrow") if days == 1 else t("due_in_days", d=days)
            rem_desc = "\n".join([
                t("due_reminder_lead", title=item['title'], d=days),
                t("course", v=item['course_name']),
                t("due_at", v=due_dt.strftime('%Y-%m-%d %H:%M')),
                t("link", v=item['source_url']),
                "",
                f"[MMU-SYNC-KEY: {rem_key}]",
            ])
            planned.append({
                "sync_key": rem_key,
                "kind": f"remind-{days}d",
                "summary": f"{tag} {title_label} - {item['title']}" + t("due_suffix", v=due_label),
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
            prefix, color = t("blended"), "7"
        elif cat == "class_change":
            prefix, color = t("class_change"), "9"
        elif cat == "assessment_week":
            prefix, color = t("assessment_week"), "11"
        else:
            prefix, color = t("assessment"), "11"

        stable = notice.get("stable_key")
        legacy = list(notice.get("legacy_keys") or [])
        main_key = f"notice:{stable}" if stable else f"notice:{disc_id}:{slug}:{date_compact}"
        timing = notice.get("timing", "timed")
        if notice.get("source") == "syllabus":
            source_line = t("source_syllabus", v=notice.get('source_title', ''))
            link_line = t("link", v=notice.get('source_url', ''))
        elif notice.get("source") == "outlook":
            source_line = t("source_outlook", v=notice.get('source_title', ''))
            link_line = t("link_outlook", v=notice.get('source_url', ''))
        else:
            source_line = t("source_post", title=notice.get('source_title', ''), forum=notice.get('forum_name', 'Announcements'))
            link_line = t("link", v=notice.get('source_url', ''))
        if timing == "date_only":
            time_line = t("date_only_line", v=start_dt.strftime('%Y-%m-%d'))
        elif timing == "week":
            time_line = t("week_line", v=notice.get('title', ''))
        else:
            time_line = t("time_line", start=start_dt.strftime('%Y-%m-%d %H:%M'), end=end_dt.strftime('%H:%M'))
        desc_lines = [
            t("course", v=notice.get('course_name', '')),
            source_line,
            time_line,
            link_line,
        ]
        if notice.get("weight"):
            desc_lines.append(t("weight", v=notice['weight']))
        if notice.get("supersedes"):
            desc_lines.append(t("superseded"))
        if notice.get("meeting_url"):
            desc_lines.append(t("meeting", v=notice['meeting_url']))
        if notice.get("excerpt"):
            desc_lines.extend(["", t("excerpt"), notice["excerpt"].strip()])
        desc_lines.extend(["", f"[MMU-SYNC-KEY: {main_key}]"])

        suffix = t("time_tba") if timing == "date_only" else ""
        ev_entry = {
            "sync_key": main_key,
            "kind": f"notice-{cat}",
            "summary": f"{prefix} {title_label} - {notice['title']}{suffix}",
            "start": _rfc3339(start_dt),
            "end": _rfc3339(end_dt),
            "color": color,
            "description": "\n".join(desc_lines),
            "source_url": notice.get("source_url", ""),
        }
        if notice.get("meeting_url"):
            ev_entry["location"] = notice["meeting_url"]
        if legacy:
            ev_entry["legacy_keys"] = [f"notice:{key}" for key in legacy if f"notice:{key}" != main_key]
        if timing in {"date_only", "week"}:
            first = start_dt.date()
            ev_entry["all_day"] = {"start": first.isoformat(),
                                   "end": (first + timedelta(days=5 if timing == "week" else 1)).isoformat()}
        planned.append(ev_entry)

        for days in _notice_reminder_days(notice, profile):
            rem_day = (start_dt - timedelta(days=days)).date()
            rem_start = datetime(rem_day.year, rem_day.month, rem_day.day, 9, 0, tzinfo=MYT)
            rem_end = rem_start + timedelta(minutes=30)
            if int(rem_end.timestamp()) < now:
                continue
            rem_key = (f"notice-remind-{days}d:{stable}" if stable
                       else f"notice-remind-{days}d:{disc_id}:{slug}:{date_compact}")
            rem_legacy = [f"notice-remind-{days}d:{key}" for key in legacy if f"notice-remind-{days}d:{key}" != rem_key]
            if cat == "blended_week":
                tag, rem_color = t("blended_tomorrow"), "7"
                lead = t("blended_lead", course=title_label, title=notice['title'])
                rem_summary = f"{tag} {title_label} - {notice['title']}"
            elif cat == "class_change":
                tag, rem_color = t("change_tomorrow"), "9"
                lead = t("change_lead", title=notice['title'], when=ev_label)
                rem_summary = f"{tag} {title_label} - {notice['title']} ({ev_label})"
            else:
                tag = t("exam_tomorrow") if days == 1 else t("exam_in_days", d=days)
                rem_color = "6" if days <= 3 else "5"
                lead = t("exam_lead", title=notice['title'], d=days)
                rem_summary = f"{tag} {title_label} - {notice['title']} ({ev_label})"

            rem_desc = "\n".join([
                lead,
                t("course", v=notice.get('course_name', '')),
                t("time_line", start=start_dt.strftime('%Y-%m-%d %H:%M'), end=end_dt.strftime('%H:%M')),
                t("link", v=notice.get('source_url', '')),
                "",
                f"[MMU-SYNC-KEY: {rem_key}]",
            ])
            reminder = {
                "sync_key": rem_key,
                "kind": f"notice-remind-{days}d",
                "summary": rem_summary,
                "start": _rfc3339(rem_start),
                "end": _rfc3339(rem_end),
                "color": rem_color,
                "description": rem_desc,
                "source_url": notice.get("source_url", ""),
            }
            if rem_legacy:
                reminder["legacy_keys"] = rem_legacy
            planned.append(reminder)

    for ev in planned:
        # The chosen notifications go on the real events (due, announcement notices). The advance-planning
        # entries (remind-Nd, notice-remind-Nd) already are reminders; alerts on them would cascade.
        if event_reminders is not None and not ev["kind"].startswith(("remind-", "notice-remind-")):
            ev["reminders"] = event_reminders if isinstance(event_reminders, str) else list(event_reminders)
        fp_fields = {k: ev[k] for k in ("summary", "start", "end", "color", "description")}
        if ev.get("location"):
            fp_fields["location"] = ev["location"]
        if "reminders" in ev:
            # Only when set: changing the notifications updates the events once; unset keeps old fingerprints.
            fp_fields["reminders"] = ev["reminders"]
        ev["fingerprint"] = hashlib.sha256(
            json.dumps(fp_fields, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
    return planned


_WEEKDAY_MAP = {
    "monday": (0, "MO", "MON"),
    "tuesday": (1, "TU", "TUE"),
    "wednesday": (2, "WE", "WED"),
    "thursday": (3, "TH", "THU"),
    "friday": (4, "FR", "FRI"),
    "saturday": (5, "SA", "SAT"),
    "sunday": (6, "SU", "SUN"),
}
_DAY3_TO_DAY2 = {day3: day2 for _, day2, day3 in _WEEKDAY_MAP.values()}
_CLIC_TIME_RE = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*(AM|PM)\s*$", re.IGNORECASE)


def _legacy_class_key(key):
    """Map class:{term}:{DAY3}:... to legacy 2-letter weekday key class:{term}:{DAY2}:..."""
    parts = str(key).split(":", 3)
    if len(parts) == 4 and parts[0] == "class":
        day2 = _DAY3_TO_DAY2.get(parts[2])
        if day2:
            return f"class:{parts[1]}:{day2}:{parts[3]}"
    return None


def _parse_clic_time(text):
    m = _CLIC_TIME_RE.match(text or "")
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(3).upper()
    if h == 12:
        h = 0 if ap == "AM" else 12
    elif ap == "PM" and h < 12:
        h += 12
    return (h, mi) if (0 <= h <= 23 and 0 <= mi <= 59) else None


def configured_term_end_date():
    """Term end from config (teaching_end_date, else 14 weeks after week1_monday), or None."""
    cfg = load_calendar_config()
    if isinstance(cfg.get("teaching_end_date"), str):
        try:
            return date.fromisoformat(cfg["teaching_end_date"].strip())
        except ValueError:
            pass
    if isinstance(cfg.get("week1_monday"), str):
        try:
            return date.fromisoformat(cfg["week1_monday"].strip()) + timedelta(days=14 * 7 - 1)
        except ValueError:
            pass
    return None


def default_term_end_date(anchor):
    return anchor + timedelta(days=97)


_TIMETABLE_META_KEY = "_timetable_meta"


def _saved_term_end_date(state, today):
    """A guessed term end saved by an earlier run, so the series does not slide every day."""
    meta = state.get(_TIMETABLE_META_KEY)
    if not isinstance(meta, dict) or not isinstance(meta.get("term_end_date"), str):
        return None
    try:
        saved = date.fromisoformat(meta["term_end_date"])
    except ValueError:
        return None
    return saved if saved >= today else None


def build_timetable_plan(clic_data, *, courses_map=None, start_date=None, term_end_date=None, duration_minutes=120, term_code=None, lang=None,
                         event_reminders=None):
    """Build weekly recurring Google Calendar events from a cached CLIC class schedule.

    event_reminders apply to newly created series only. They are not part of the fingerprint: existing
    series are never updated automatically, and a changed fingerprint would stop the run for review."""
    t = _translator(lang)
    schedule = (clic_data or {}).get("class_schedule") or {}
    records = schedule.get("records") or []
    if not records:
        return []
    term_label = schedule.get("term") or ""
    if not term_code:
        att_term = ((clic_data or {}).get("attendance") or {}).get("term") or term_label
        m_term = re.search(r"\b(\d{4})\b", att_term)
        term_code = m_term.group(1) if m_term else "term"

    anchor = start_date if isinstance(start_date, date) else datetime.now(MYT).date()
    if term_end_date is None:
        term_end_date = configured_term_end_date() or default_term_end_date(anchor)

    until_utc = f"{term_end_date.strftime('%Y%m%d')}T155959Z"
    rrule = f"RRULE:FREQ=WEEKLY;UNTIL={until_utc}"
    planned = []
    seen_keys = set()

    for rec in records:
        if not isinstance(rec, dict):
            continue
        if (rec.get("status") or "Enrolled").strip().lower() not in {"enrolled", ""}:
            continue
        wd_info = _WEEKDAY_MAP.get((rec.get("day") or "").strip().lower())
        hm = _parse_clic_time(rec.get("start_time"))
        code = (rec.get("course_code") or "").strip().upper()
        comp = (rec.get("course_component") or "Class").strip()
        if not wd_info or not hm or not code:
            continue
        py_wd, _, short_day = wd_info
        delta = (py_wd - anchor.weekday()) % 7
        first_day = anchor + timedelta(days=delta)
        if first_day > term_end_date:
            continue
        start_dt = datetime(first_day.year, first_day.month, first_day.day, hm[0], hm[1], tzinfo=MYT)
        end_dt = start_dt + timedelta(minutes=duration_minutes)
        hhmm = f"{hm[0]:02d}:{hm[1]:02d}"
        sync_key = f"class:{term_code}:{short_day}:{code}:{comp}:{hhmm}"
        if sync_key in seen_keys:
            continue
        seen_keys.add(sync_key)
        full_title = (courses_map or {}).get(code)
        summary = f"{t('class')} {code} {full_title} ({comp})" if full_title else f"{t('class')} {code} ({comp})"
        room = (rec.get("room") or "").strip()
        color = "9" if comp.lower() == "lecture" else "1"
        desc = "\n".join([
            t("term", v=term_label or term_code),
            t("course", v=code + (f" - {full_title}" if full_title else "")),
            t("class_type", v=comp),
            t("room", v=room or 'TBA'),
            t("repeats_until", v=term_end_date.isoformat()),
            "",
            f"[MMU-SYNC-KEY: {sync_key}]",
        ])
        ev = {
            "sync_key": sync_key,
            "kind": "class-recurring",
            "summary": summary,
            "start": _rfc3339(start_dt),
            "end": _rfc3339(end_dt),
            "rrule": rrule,
            "location": room,
            "color": color,
            "description": desc,
        }
        ev["fingerprint"] = hashlib.sha256(
            json.dumps({**{k: ev[k] for k in ("summary", "rrule", "location", "color", "description")},
                        "start_time": hhmm, "duration_minutes": duration_minutes}, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        if event_reminders is not None:
            ev["reminders"] = event_reminders if isinstance(event_reminders, str) else list(event_reminders)
        planned.append(ev)
    return planned


def _reminders_requested(plan):
    return any("reminders" in ev for ev in plan)


_REMINDERS_PROVIDER_HINT = ("Custom event notifications need the built-in Google Calendar connection. Run .\\mmu.cmd calendar-auth "
                            "(or set MMU_CALENDAR_PROVIDER=native), or go back to the calendar default with "
                            ".\\mmu.cmd configure -EventReminders default.")


def _reminders_provider_blocked(plan, existing):
    """True when the plan asks for event notifications but the selected provider cannot set them."""
    provider = getattr(existing, "provider", None)
    return _reminders_requested(plan) and not getattr(provider, "supports_reminders", False)


def _raise_if_reminders_unsupported(plan, existing):
    if _reminders_provider_blocked(plan, existing):
        raise CalendarWriteBlocked({"status": "blocked", "error": "calendar_write_blocked",
                                    "reason": "event_reminders_unsupported_provider", "writes_performed": 0,
                                    "hint": _REMINDERS_PROVIDER_HINT})


_TIMETABLE_REVIEW_HINT = (
    "The planned class series differs from the one already in Google Calendar (or was saved by an older version). "
    "Nothing was written. Check the series in Google Calendar and fix it by hand if the schedule really changed, "
    "then run: .\\mmu.cmd calendar-sync -AcceptTimetable"
)


def sync_timetable_to_google_calendar(*, calendar_id=None, dry_run=False, duration_minutes=120, term_end_date=None,
                                      now=None, accept_current=False):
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
            state[ev["sync_key"]] = {"event_id": remote["id"], "fingerprint": ev["fingerprint"], "summary": ev["summary"],
                                     "synced_at": int(time.time()), "accepted": True}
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
        if remote is not None and not (local and local.get("event_id") == remote["id"]
                                       and local.get("fingerprint") == ev["fingerprint"]):
            needs_review.append({"sync_key": ev["sync_key"], "summary": ev.get("summary")})
    if needs_review:
        # Checked before any write: a recurring series is never half-updated.
        raise CalendarWriteBlocked({"status": "blocked", "error": "timetable_update_requires_review",
                                    "reason": "timetable_update_requires_review", "writes_performed": 0,
                                    "review_required": needs_review, "hint": _TIMETABLE_REVIEW_HINT})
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
            state[key] = {"event_id": event_id, "fingerprint": ev["fingerprint"], "summary": ev["summary"], "synced_at": int(time.time())}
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


def _resolve_gcalendar_exe(cmd_path):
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
    app_data = Path(app_data_env) if app_data_env else (Path.home() / ".gemini" / "antigravity")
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


def _find_gcalendar():
    found = shutil.which("gcalendar")
    if found:
        return _resolve_gcalendar_exe(found) or [found]
    fallback = Path.home() / ".gemini" / "config" / "plugins" / "gcalendar" / "skills" / "gcalendar" / "scripts" / "gcalendar.cmd"
    if fallback.is_file():
        return _resolve_gcalendar_exe(fallback) or [str(fallback)]
    raise MoodleError("gcalendar_unavailable", "No Google Calendar provider. Run .\\mmu.cmd calendar-sync (it connects first) or .\\mmu.cmd export-ics (zero setup).")


def _sanitize_for_cmd_shim(args):
    """Avoid Windows cmd.exe truncation and metacharacter expansion when calling .cmd shims."""
    cleaned = []
    for arg in args:
        text = str(arg).replace("\r\n", "\n").replace("\r", "\n").translate(_CMD_SHIM_TRANSLATION)
        if "\n" in text:
            text = " · ".join(line.strip() for line in text.splitlines() if line.strip())
        cleaned.append(text)
    return cleaned


def _run_gcal(args):
    exe = _find_gcalendar()
    is_cmd = exe[0].lower().endswith((".cmd", ".bat"))
    final_args = _sanitize_for_cmd_shim(args) if is_cmd else [str(a) for a in args]
    cmd = exe + final_args
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45, check=False)
    except subprocess.TimeoutExpired:
        # A timed-out write may still have reached Google Calendar; callers report it as such.
        raise MoodleError("gcalendar_timeout", "gcalendar did not answer within 45 seconds.") from None
    except OSError:
        raise MoodleError("gcalendar_unavailable", "gcalendar could not be started.") from None
    if proc.returncode != 0:
        raise MoodleError("gcalendar_error", (proc.stderr or proc.stdout or "gcalendar command failed").strip()[:400])
    return proc.stdout


def _fetch_existing_mmu_events(calendar_id="primary"):
    existing = _ExistingEvents()
    existing.provider = gcal_provider.select(_run_gcal, _find_gcalendar)
    rows = existing.provider.search_events(calendar_id, max_results=SEARCH_LIMIT)
    more = isinstance(rows, dict) and bool(rows.get("nextPageToken"))
    if isinstance(rows, dict):
        rows = rows.get("items", rows.get("events"))
    if not isinstance(rows, list):
        raise MoodleError("gcalendar_invalid_response", "gcalendar search returned an invalid event list.")
    existing.truncated = more or len(rows) >= SEARCH_LIMIT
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


def _as_series_row(row):
    """Map an occurrence of a recurring event to its series (the id the timetable sync saved)."""
    series_id = row.get("recurringEventId")
    if isinstance(series_id, str) and series_id and series_id != row["id"]:
        return {**row, "id": series_id, "occurrence_id": row["id"]}
    return row


class CalendarSyncStopped(Exception):
    """A calendar run stopped with a structured, already-safe JSON payload."""

    def __init__(self, payload):
        super().__init__(payload.get("error", "calendar_sync_stopped"))
        self.payload = payload


class CalendarWriteIncomplete(CalendarSyncStopped):
    """Some Google Calendar writes may have happened, but the run did not finish cleanly."""


class CalendarWriteBlocked(CalendarSyncStopped):
    """The local data is not trustworthy enough to write to Google Calendar; nothing was written."""


SEARCH_LIMIT = 250
_AUTH_ERRORS = {"login_required", "account_mismatch", "account_unverified", "session_changed",
                "account_not_pinned", "origin_mismatch", "space_mismatch"}
_GATE_HINTS = {
    "account_mismatch": "The local snapshot belongs to a different account than the bound one. Run mmu.cmd verify-account, then refresh.",
    "snapshot_paused": "Sync is paused. Run mmu.cmd resume, then refresh.",
    "snapshot_never_synced": "No successful refresh yet. Run mmu.cmd refresh first.",
    "last_refresh_failed_auth": "The last refresh failed because the eBwise session is not signed in or not the bound account. "
                                "Sign in again in the dedicated window, run mmu.cmd refresh, then retry.",
}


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


def _gate_or_raise(snapshot, pin):
    reason = write_gate(snapshot, pin)
    if reason:
        raise CalendarWriteBlocked({"status": "blocked", "error": "calendar_write_blocked", "reason": reason,
                                    "writes_performed": 0, "hint": _GATE_HINTS[reason]})


def _scheduled_calendar_write_gate(calendar_id):
    """Background writes require existing consent and must target the saved calendar."""
    if os.getenv("MMU_SCHEDULED_RUN") != "1":
        return
    from .ego_runtime import is_module_enabled
    if not is_module_enabled("calendar_auto_write"):
        raise CalendarWriteBlocked({"status": "blocked", "error": "calendar_write_blocked",
                                    "reason": "calendar_auto_write_not_authorized", "writes_performed": 0,
                                    "hint": "Run .\\mmu.cmd calendar-sync interactively to review the changes and authorize background writes."})
    if calendar_id != saved_calendar_target():
        raise CalendarWriteBlocked({"status": "blocked", "error": "calendar_write_blocked",
                                    "reason": "calendar_target_not_authorized", "writes_performed": 0,
                                    "hint": "Background sync writes only to the saved calendar. Run .\\mmu.cmd calendar-sync interactively."})


class _ExistingEvents(dict):
    truncated = False


def _existing_for_plan(calendar_id, plan, state):
    """Remote MMU events by sync key. When the search hit its limit, fall back to locally saved
    event IDs so events beyond the limit are updated in place instead of duplicated."""
    existing = _fetch_existing_mmu_events(calendar_id)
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


def _safe_load_clic_cache(pin, now=None):
    try:
        from .clic_store import load_clic_cache
        return load_clic_cache(pin, now=now)
    except (OSError, ValueError, MoodleError):
        return None


def _announcement_dates(pin, deep, now):
    clic = _safe_load_clic_cache(pin, now=now)
    return extract_announcement_notices(deep.get("discussions", []), **({"clic_data": clic} if clic else {}))


def sync_to_google_calendar(*, calendar_id=None, dry_run=False, now=None):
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
    syllabus_notices, syllabus_undated = load_syllabus_notices(pin, week1_monday=parsed_notices["week1_monday"], snapshot=snapshot)
    notices = merge_notices(parsed_notices["notices"], syllabus_notices, outlook_notices=outlook_notices)
    undated = parsed_notices.get("undated", []) + syllabus_undated
    plan_options = {"notices": notices, "now": now}
    if reminder_profile != "active":
        plan_options["reminder_profile"] = reminder_profile
    event_reminders = saved_event_reminders()
    if event_reminders is not None:
        plan_options["event_reminders"] = event_reminders
    plan = build_calendar_plan(items, **plan_options)
    ambiguous = (any(notice.get("review_required") for notice in notices) or
                 any(item.get("reason") == "ambiguous_reschedule" for item in undated))
    if dry_run:
        result = {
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
        preview = result
        reason = write_gate(snapshot, pin)
        preview["write_gate"] = {"status": "blocked", "reason": reason, "hint": _GATE_HINTS[reason]} if reason else {"status": "open"}
        if ambiguous:
            preview["write_gate"] = {"status": "blocked", "reason": "ambiguous_correction",
                                     "hint": "Review the original announcements and calendar before syncing."}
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
            preview["write_gate"] = {"status": "blocked", "reason": "event_reminders_unsupported_provider",
                                     "hint": _REMINDERS_PROVIDER_HINT}
        by_key = {ev["sync_key"]: action for action, ev in actions}
        for event in preview["events"]:
            event["action"] = by_key[event["sync_key"]]
        preview["remote_comparison"] = {"status": "ok", **{
            f"would_{name}": sum(1 for action, _ in actions if action == name) for name in ("create", "update", "skip")}}
        preview["preview_hash"] = _preview_hash(calendar_id, plan, by_key)
        return preview

    _scheduled_calendar_write_gate(calendar_id)

    if ambiguous:
        raise CalendarWriteBlocked({"status": "blocked", "error": "calendar_write_blocked", "reason": "ambiguous_correction",
                                    "writes_performed": 0, "hint": "Review the original announcements and calendar before syncing."})
    _gate_or_raise(snapshot, pin)
    state = _read_state(calendar_id)
    existing, search_truncated = _existing_for_plan(calendar_id, plan, state)
    _raise_if_reminders_unsupported(plan, existing)
    created, updated, skipped = [], [], []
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
                existing.provider.update_event(calendar_id, remote_id, ev)
                if remote is not None:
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
            if remote is None:
                row = existing.provider.create_event(calendar_id, ev)
                event_id, link = row["id"], row.get("htmlLink")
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
        "remote_search_truncated": search_truncated,
        "created": created,
        "updated": updated,
        "skipped": skipped,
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


def _preview_hash(calendar_id, plan, actions_by_key=None):
    rows = [
        (ev["sync_key"], ev["fingerprint"], (actions_by_key or {}).get(ev["sync_key"], "planned"))
        for ev in sorted(plan, key=lambda e: e["sync_key"])
    ]
    raw = json.dumps({"calendar_id": calendar_id, "rows": rows}, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


_NOT_CONNECTED_CODES = {"gcalendar_auth_required", "gcalendar_unavailable", "gcalendar_token_error"}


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
    if (preview.get("review_required") or preview.get("write_gate", {}).get("status") == "blocked"
            or comp.get("status") != "ok" or preview.get("remote_search_truncated")):
        gate = preview.get("write_gate") or {}
        reason = gate.get("reason") or comp.get("error") or "preview_incomplete"
        raise CalendarWriteBlocked({"status": "blocked", "error": "calendar_write_blocked", "reason": reason,
                                    "writes_performed": 0,
                                    "hint": gate.get("hint") or "Fix the problem above, then run .\\mmu.cmd calendar-sync again."})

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
        res = sync_to_google_calendar(calendar_id=calendar_id, dry_run=False)
    else:
        res = {"status": "up_to_date", "writes_performed": 0, "skipped_count": skip_n}

    if res.get("status") in {"ok", "up_to_date"} and is_saved_target and not cal_prefs.get("auto_write_authorized", False):
        cal_prefs["manual_write_confirmed"] = True
        preset = os.getenv("MMU_CALENDAR_AUTO_ANSWER", "").strip().lower()
        if preset in {"y", "yes", "n", "no"}:
            # setup.ps1 already asked this question; do not ask it twice.
            auto_ans = preset
        else:
            print("\nAlso update Google Calendar automatically after each background sync? [y/N] ",
                  end="", file=sys.stderr, flush=True)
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


def _format_weekly_digest_text(res):
    lines = [
        f"MMU Weekly Digest ({res.get('generated_at', '')[:16].replace('T', ' ')})",
        f"Active courses: {res.get('active_courses', 0)}",
    ]
    deadlines = res.get("upcoming_deadlines") or []
    lines.append("")
    lines.append(f"Upcoming Deadlines ({len(deadlines)}):")
    if not deadlines:
        lines.append("  (none)")
    for item in deadlines:
        due = item.get("due_local") or item.get("due_date") or "?"
        days_left = item.get("days_left")
        left_str = f" ({days_left}d left)" if days_left is not None else ""
        status = item.get("submission_status")
        status_str = f" [{status}]" if status else ""
        lines.append(f"  - [{item.get('course_code', '?')}] {item.get('title', '')} — {due}{left_str}{status_str}")

    notices = res.get("upcoming_announcement_notices") or []
    lines.append("")
    lines.append(f"Upcoming Announcement Notices ({len(notices)}):")
    if not notices:
        lines.append("  (none)")
    for item in notices:
        when = item.get("start_local") or item.get("event_date") or "?"
        lines.append(f"  - [{item.get('course_code', '?')}] {item.get('title', '')} — {when}")

    recent = res.get("recent_announcements") or []
    flagged = [a for a in recent if a.get("action_flagged")]
    lines.append("")
    lines.append(f"Recent Announcements ({len(recent)} in last {res.get('recent_announcements_days', 14)}d, {len(flagged)} action-flagged):")
    for item in flagged[:5]:
        lines.append(f"  - [ACTION] [{item.get('course_code', '?')}] {item.get('title', '')} ({item.get('date_local', '')})")
    if not flagged and recent:
        for item in recent[:3]:
            lines.append(f"  - [{item.get('course_code', '?')}] {item.get('title', '')} ({item.get('date_local', '')})")
    lines.append("")
    lines.append("Tip: Run .\\mmu.cmd weekly-digest -Json for raw JSON.")
    return "\n".join(lines)


def main():
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sync", "digest", "timetable"))
    parser.add_argument("--calendar-id", default=None,
                        help="Google Calendar ID for this run; default is the saved target (configure -CalendarId), else primary")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--duration-minutes", type=int, default=120)
    parser.add_argument("--term-end-date", default=None)
    parser.add_argument("--accept-current", action="store_true",
                        help="timetable only: record the class series already in Google Calendar as current; writes nothing to the calendar")
    parser.add_argument("--json", action="store_true", help="digest only: print raw JSON")
    args = parser.parse_args()
    if args.accept_current and (args.action != "timetable" or args.dry_run):
        parser.error("--accept-current applies only to timetable, without --dry-run")
    try:
        if args.action == "sync":
            _require_local_opt_in()
            if not args.dry_run and os.getenv("MMU_SCHEDULED_RUN") != "1":
                if not (sys.stdin.isatty() and sys.stderr.isatty()):
                    raise CalendarWriteBlocked({"status": "blocked", "error": "calendar_write_blocked",
                                                "reason": "interactive_confirmation_required", "writes_performed": 0})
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
