"""Local read-only student dashboard: `mmu.cmd dashboard`.

Shows today's CLiC classes, a month calendar of upcoming deadlines, recent course announcements and
attendance, with the freshness of each source. It only reads the encrypted caches of the locally
pinned account. It never syncs, writes caches, exports files or contacts MMU.

The page is built in memory and served by a small standard-library HTTP server that:
- listens on 127.0.0.1 with a random port and answers one exact capability path
  (`/d/<random token>`); everything else gets an empty 404;
- checks the Host header (DNS-rebinding guard), sends no CORS headers, keeps no access log;
- sends `Cache-Control: no-store` and a CSP that allows only this page's own inline style and script
  (by hash), with no external assets, frames, forms or network requests;
- stops after a period without requests, or when the student presses Ctrl+C.
Every value from the caches is HTML-escaped server-side, embedded JSON escapes `<`, `>` and `&`, and
the script renders text with textContent only.
"""
import argparse
import base64
import hashlib
import hmac
import html
import json
import re
import secrets
import socketserver
import sys
import threading
import time
import webbrowser
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .announcements_store import cache_freshness
from .client import MoodleError
from .clic_store import clic_freshness
from .local_fs import emit, failure

try:
    from zoneinfo import ZoneInfo

    TZ = ZoneInfo("Asia/Kuala_Lumpur")
except Exception:  # tzdata missing on some Windows Pythons; Malaysia has used UTC+8 without DST since 1982.
    TZ = timezone(timedelta(hours=8), "Asia/Kuala_Lumpur")

IDLE_MINUTES = 15
_EBWISE_HOST = "ebwise.mmu.edu.my"
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
              "October", "November", "December")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CLOCK = re.compile(r"^(\d{1,2}):(\d{2})\s*([AP]M)?$", re.IGNORECASE)
_CLASS_DATE = re.compile(r"^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
                         r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})$",
                         re.IGNORECASE)
_LIMITS = {"calendar": 400, "announcements": 12, "attendance": 60, "classes": 30, "coming_up": 8}

_TEXT = {
    "en": {
        "lang": "en", "title": "MMU dashboard", "brand": "MMU Academic Agent", "tagline": "Dashboard · this PC only",
        "as_of": "Shown {time} Malaysia time. Read-only view of the encrypted data on this PC. "
                 "This page does not sync or save anything; reload it after a sync.",
        "sources": "Data sources",
        "src_ebwise": "eBwise deadlines", "src_announcements": "Course announcements",
        "src_timetable": "CLiC timetable", "src_attendance": "CLiC attendance",
        "fresh": "Recently synced", "stale": "Out of date", "failed": "Last sync failed", "paused": "Sync paused",
        "missing": "Not synced yet", "unreadable": "Could not be read",
        "unavailable": "Needs eBwise data first", "updated": "updated {time}", "run": "Run {cmd}",
        "today": "Today's classes", "today_date": "{date}",
        "no_classes": "No classes dated today in the cached CLiC timetable.",
        "no_timetable": "No CLiC timetable on this PC yet.",
        "unknown_days": "Some cached classes have no verified date. Check the CLiC timetable.",
        "classes_note": "Dated entries from the cached CLiC timetable. Check CLiC for changes or dates outside this view.",
        "deadlines": "Deadlines", "prev": "Previous month", "next": "Next month", "today_btn": "Today",
        "calendar": "Deadline calendar", "coming_up": "Coming up",
        "no_deadlines": "No upcoming deadlines in the data on this PC.",
        "no_deadline_data": "Deadlines could not be loaded from the data on this PC.",
        "verified": "eBwise due date", "unverified": "Date read from an announcement; check the post",
        "unverified_event": "Calendar action date; confirm the deadline in eBwise",
        "has_unverified": "includes unverified dates",
        "items": "{n} due", "no_items": "nothing due", "day_empty": "Nothing due on this day.",
        "needs_js": "The calendar needs JavaScript. The list below shows what is coming up.",
        "announcements": "Recent announcements (14 days)",
        "no_announcements": "No announcements in the last 14 days.",
        "no_announcement_data": "Announcements could not be loaded from the data on this PC.",
        "flagged": "Action", "attendance": "Attendance", "no_attendance": "No attendance records on this PC yet.",
        "at_risk": "Below {pct}%", "attendance_unknown": "not recorded",
        "submission": "Submission: {v}", "open": "Open in eBwise",
        "footer": "Only this PC can open this page through its private address. It stops after {min} minutes "
                  "without use. Press Ctrl+C in PowerShell to stop it now.",
        "error_page": "The dashboard could not read the data on this PC. Close this tab and run .\\mmu.cmd doctor.",
        "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "months": list(_MONTHS_EN), "date_fmt": "{wd} {d} {month} {y}", "day_fmt": "{d} {month} {y}",
        "month_fmt": "{month} {y}",
    },
    "zh": {
        "lang": "zh-Hans", "title": "MMU 学习面板", "brand": "MMU Academic Agent", "tagline": "学习面板 · 仅限本机",
        "as_of": "生成于马来西亚时间 {time}。只读显示本机加密保存的数据，本页面不会同步或保存任何内容；同步后刷新即可。",
        "sources": "数据来源",
        "src_ebwise": "eBwise 截止日期", "src_announcements": "课程公告",
        "src_timetable": "CLiC 课表", "src_attendance": "CLiC 出勤",
        "fresh": "近期已同步", "stale": "已过时", "failed": "上次同步失败", "paused": "同步已暂停",
        "missing": "尚未同步", "unreadable": "无法读取",
        "unavailable": "需要先有 eBwise 数据", "updated": "更新于 {time}", "run": "运行 {cmd}",
        "today": "今天的课", "today_date": "{date}",
        "no_classes": "本机 CLiC 课表中没有标注为今天的课程。",
        "no_timetable": "本机还没有 CLiC 课表。",
        "unknown_days": "部分课表记录缺少可核实的日期，请在 CLiC 核对课表。",
        "classes_note": "显示本机 CLiC 课表中有日期的记录。临时调整或未覆盖的日期请在 CLiC 核对。",
        "deadlines": "截止日期", "prev": "上个月", "next": "下个月", "today_btn": "今天",
        "calendar": "截止日期日历", "coming_up": "即将到期",
        "no_deadlines": "本机数据中没有即将到期的任务。",
        "no_deadline_data": "无法从本机数据读取截止日期。",
        "verified": "eBwise 截止日期", "unverified": "日期取自公告文字，未经核实，请查看原帖",
        "unverified_event": "日历活动日期，请在 eBwise 核对截止时间",
        "has_unverified": "含未核实日期",
        "items": "{n} 项", "no_items": "无任务", "day_empty": "这一天没有到期任务。",
        "needs_js": "日历需要 JavaScript。下面的列表显示即将到期的任务。",
        "announcements": "最近公告（14 天）",
        "no_announcements": "最近 14 天没有公告。",
        "no_announcement_data": "无法从本机数据读取公告。",
        "flagged": "需处理", "attendance": "出勤", "no_attendance": "本机还没有出勤记录。",
        "at_risk": "低于 {pct}%", "attendance_unknown": "未记录",
        "submission": "提交状态：{v}", "open": "在 eBwise 打开",
        "footer": "只有本机能通过这个私有地址打开本页面。闲置 {min} 分钟后自动停止。在 PowerShell 按 Ctrl+C 可立即停止。",
        "error_page": "学习面板无法读取本机数据。请关闭此标签页并运行 .\\mmu.cmd doctor。",
        "weekdays": ["一", "二", "三", "四", "五", "六", "日"],
        "months": [f"{n}月" for n in range(1, 13)], "date_fmt": "{y}年{month}{d}日 周{wd}", "day_fmt": "{y}年{month}{d}日",
        "month_fmt": "{y}年{month}",
    },
}
_FIX = {"ebwise": r".\mmu.cmd refresh", "announcements": r".\mmu.cmd deep-sync",
        "timetable": r".\mmu.cmd clic-sync", "attendance": r".\mmu.cmd clic-sync"}
_JS_KEYS = ("weekdays", "months", "day_fmt", "month_fmt", "verified", "unverified", "unverified_event", "has_unverified", "items",
            "no_items", "day_empty", "submission", "open")

_EXTRA_CSS = """
.lead{max-width:70ch}
.sources{list-style:none;padding:0;margin:14px 0;display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:8px}
.src{background:#fff;border:1px solid #d2dded;border-left:5px solid #2e7d32;border-radius:10px;padding:8px 12px}
.src span{display:block}
.src-name{font-weight:650}
.src-state,.src-fix{font-size:.9rem;color:#324970}
.s-stale,.s-paused{border-left-color:#b8770a}
.s-missing,.s-unreadable,.s-unavailable,.s-failed{border-left-color:#b3261e}
.list{list-style:none;padding:0;margin:8px 0 0}
.list li{padding:10px 0;border-bottom:1px solid #e3eaf5}
.list li:last-child{border-bottom:0}
.meta{display:block;font-size:.9rem;color:#324970}
.badge{display:inline-block;font-size:.8rem;font-weight:650;border-radius:6px;padding:1px 7px;margin-left:6px;background:#e3f1e5;color:#1b5e20}
.badge.warn{background:#fff3d6;color:#704200}
.badge.risk{background:#fde7e5;color:#8c1d18}
.note{font-size:.9rem}
.calnav{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:12px 0}
.calnav button{min-width:44px;min-height:44px}
.list a{display:inline-flex;align-items:center;min-width:44px;min-height:44px}
.calnav h3{flex:1;border:0;padding:0;margin:0;font-size:1.05rem;letter-spacing:0;min-width:8em}
.month{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px}
.dow{text-align:center;font-size:.8rem;font-weight:650;color:#324970;padding:4px 0}
.month button{padding:4px 2px;min-width:0;width:100%;display:flex;flex-direction:column;align-items:center;gap:2px;font-weight:500}
.month button.has{background:#eef4ff;border-color:#2463d4;font-weight:700}
.month button.unv{border-style:dashed;border-color:#b8770a}
.month button[aria-current=date]{box-shadow:inset 0 0 0 2px #091b38}
.month button[aria-pressed=true]{background:#164aab;color:#fff}
.count{font-size:.75rem}
.day-week{display:none}
@media(max-width:480px){
  .month{grid-template-columns:repeat(4,minmax(44px,1fr))}
  .month .dow,.month .pad{display:none}
  .month button{min-width:44px;min-height:44px}
  .day-week{display:block;font-size:.75rem;color:inherit}
}
#cal-detail{margin-top:14px}
#cal-detail h3{border:0;padding:0;font-size:1rem;letter-spacing:0}
.site-footer{max-width:1500px;margin:auto;padding:0 4vw 40px;color:#3c5273;font-size:.9rem}
"""


def _clean(value, limit=160):
    """Plain single-line text with control and bidi-override characters removed; bounded length."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    text = " ".join(_CONTROL.sub(" ", text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "\u2026"


def _safe_url(value):
    """Only plain https links to eBwise survive; anything else (javascript:, other hosts, credentials) is dropped."""
    if not isinstance(value, str) or len(value) > 500:
        return None
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.hostname != _EBWISE_HOST or port or parts.username or parts.password:
        return None
    if _CONTROL.search(value) or " " in value:
        return None
    return urlunsplit(("https", _EBWISE_HOST, parts.path or "/", parts.query, ""))


def _when(epoch):
    if type(epoch) is not int or epoch <= 0:
        return None
    return datetime.fromtimestamp(epoch, TZ).strftime("%Y-%m-%d %H:%M")


def _clock_minutes(text):
    match = _CLOCK.match(_clean(text, 16))
    if not match:
        return 24 * 60
    hour, minute, half = int(match.group(1)), int(match.group(2)), (match.group(3) or "").upper()
    if half == "PM" and hour != 12:
        hour += 12
    elif half == "AM" and hour == 12:
        hour = 0
    return hour * 60 + minute if hour < 24 and minute < 60 else 24 * 60


def _lang():
    try:
        from .calendar_sync import calendar_language
        lang = calendar_language()
    except Exception:
        lang = "en"
    return lang if lang in _TEXT else "en"


# ---- reading local caches (read-only) ------------------------------------------------------------

def _snapshot_state(pin, now):
    from .snapshot_codec import snapshot_status
    from .snapshot_store import _read_snapshot
    try:
        status = snapshot_status(_read_snapshot(pin), pin, now=now)
    except FileNotFoundError:
        return {"status": "missing"}
    except (OSError, ValueError, MoodleError):
        return {"status": "unreadable"}
    synced = status.get("last_successful_sync")
    if not synced:
        return {"status": "missing"}
    state = ("paused" if status.get("paused") else "failed" if status.get("last_error") else
             "fresh" if status.get("freshness") == "fresh_snapshot" else "stale")
    return {"status": state, "synced_at": synced}


def _digest(pin, now):
    from .calendar_sync import weekly_digest
    try:
        return weekly_digest(days=14, now=now, pin=pin), None
    except FileNotFoundError:
        return None, "missing"
    except (OSError, ValueError, KeyError, TypeError, MoodleError):
        return None, "unreadable"


def _clic(pin, now):
    from .clic_store import load_clic_cache
    try:
        return load_clic_cache(pin, now=now), None
    except FileNotFoundError:
        return None, "missing"
    except (OSError, ValueError):
        return None, "unreadable"


def collect(*, pin, now=None, lang=None, idle_minutes=IDLE_MINUTES):
    """Read the pinned account's local caches once and build the page model. Never syncs or writes."""
    from .account_identity import load_pin

    def verify_pin():
        if load_pin() != pin:
            raise MoodleError("account_mismatch", "The pinned account changed. Restart the dashboard.")

    verify_pin()
    now = int(time.time()) if now is None else int(now)
    digest, digest_error = _digest(pin, now)
    clic, clic_error = _clic(pin, now)
    snapshot = _snapshot_state(pin, now)
    verify_pin()
    return build_model(now=now, snapshot=snapshot, digest=digest, digest_error=digest_error,
                       clic=clic, clic_error=clic_error, lang=lang or _lang(), idle_minutes=idle_minutes)


# ---- page model (pure; no I/O) -------------------------------------------------------------------

def _clic_section(clic, clic_error, key, now):
    if not isinstance(clic, dict):
        return (clic_error or "missing"), None
    if key in (clic.get("deleted_sections") or []) or not isinstance(clic.get(key), dict):
        return "missing", None
    stamps = clic.get("section_synced_at")
    synced = stamps.get(key) if isinstance(stamps, dict) else clic.get("synced_at")
    if type(synced) is not int or synced <= 0:
        return "missing", None
    return ("fresh" if clic_freshness(synced, now=now) == "fresh" else "stale"), synced


def _course(value):
    text = _clean(value, 200)
    head = text.split(" - ", 1)[0].strip()
    return _clean(head if 2 <= len(head) <= 16 else text, 24)


def _valid_day(value):
    if not _DATE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _class_date(record, synced_at):
    """Resolve CLiC's yearless date label near the sync date, checking its weekday."""
    match = _CLASS_DATE.fullmatch(_clean(record.get("date_label"), 60))
    if not match or type(synced_at) is not int or synced_at <= 0:
        return None
    try:
        reference = datetime.fromtimestamp(synced_at, TZ).date()
        month = next(i for i, name in enumerate(_MONTHS_EN, 1) if name.lower() == match[2].lower())
        candidates = []
        for year in (reference.year - 1, reference.year, reference.year + 1):
            try:
                candidates.append(date(year, month, int(match[3])))
            except ValueError:
                pass
        if not candidates:
            return None
        day = min(candidates, key=lambda d: abs((d - reference).days))
        return day if _DAYS[day.weekday()].lower() == match[1].lower() else None
    except (OSError, OverflowError, ValueError, StopIteration):
        return None


def build_model(*, now, snapshot, digest, digest_error=None, clic=None, clic_error=None, lang="en",
                idle_minutes=IDLE_MINUTES):
    lang = lang if lang in _TEXT else "en"
    local = datetime.fromtimestamp(int(now), TZ)
    today = local.date()
    snapshot = snapshot if isinstance(snapshot, dict) else {"status": "missing"}
    digest = digest if isinstance(digest, dict) else None

    sources = [{"key": "ebwise", "status": snapshot.get("status", "missing"), "synced_at": snapshot.get("synced_at")}]
    if digest is None:
        state = "unreadable" if digest_error == "unreadable" else "unavailable"
        sources.append({"key": "announcements", "status": state, "synced_at": None})
    else:
        deep_at = digest.get("deep_synced_at")
        state = "missing" if type(deep_at) is not int or deep_at <= 0 else (
            "fresh" if cache_freshness(deep_at, now=now) == "fresh" else "stale")
        sources.append({"key": "announcements", "status": state, "synced_at": deep_at if state != "missing" else None})
    for key, section in (("timetable", "class_schedule"), ("attendance", "attendance")):
        state, synced = _clic_section(clic, clic_error, section, now)
        sources.append({"key": key, "status": state, "synced_at": synced})
    by_key = {s["key"]: s for s in sources}

    classes = None
    unknown_class_days = 0
    if by_key["timetable"]["status"] in {"fresh", "stale"}:
        classes = []
        for record in (clic["class_schedule"].get("records") or [])[:300]:
            if not isinstance(record, dict):
                continue
            if _clean(record.get("status"), 20).lower() not in {"", "enrolled"}:
                continue
            day = _class_date(record, by_key["timetable"]["synced_at"])
            if day is None:
                unknown_class_days += 1
                continue
            if day != today:
                continue
            classes.append({"time": _clean(record.get("start_time"), 12), "course": _clean(record.get("course_code"), 16),
                            "component": _clean(record.get("course_component"), 24), "room": _clean(record.get("room"), 60),
                            "_order": _clock_minutes(record.get("start_time"))})
        classes.sort(key=lambda c: (c["_order"], c["course"]))
        for item in classes:
            item.pop("_order")
        classes = classes[:_LIMITS["classes"]]

    calendar = None
    announcements = None
    if digest is not None:
        calendar = []
        for row in digest.get("upcoming_deadlines") or []:
            if not isinstance(row, dict):
                continue
            due = _clean(row.get("due_local"), 16)
            if not _valid_day(due[:10]):
                continue
            is_event = row.get("module") == "event"
            calendar.append({"date": due[:10], "time": due[11:16] or None, "course": _clean(row.get("course_code"), 24),
                             "title": _clean(row.get("title")) or "?", "kind": "event" if is_event else "deadline",
                             "verified": not is_event,
                             "status": _clean(row.get("submission_status"), 40) or None, "url": _safe_url(row.get("source_url"))})
        for row in digest.get("upcoming_announcement_notices") or []:
            if not isinstance(row, dict):
                continue
            day = _clean(row.get("event_date") or row.get("start_local"), 16)[:10]
            if not _valid_day(day):
                continue
            calendar.append({"date": day, "time": None, "course": _clean(row.get("course_code"), 24),
                             "title": _clean(row.get("title")) or "?", "kind": "notice", "verified": False,
                             "status": None, "url": _safe_url(row.get("source_url"))})
        calendar.sort(key=lambda i: (i["date"], i["time"] or "99:99", i["course"], i["title"]))
        calendar = calendar[:_LIMITS["calendar"]]

        announcements = []
        for row in digest.get("recent_announcements") or []:
            if not isinstance(row, dict):
                continue
            announcements.append({"date": _clean(row.get("date_local"), 16), "course": _clean(row.get("course_code"), 24),
                                  "title": _clean(row.get("title")) or "?", "flagged": row.get("action_flagged") is True,
                                  "url": _safe_url(row.get("source_url"))})
        announcements.sort(key=lambda a: a["date"], reverse=True)
        announcements = announcements[:_LIMITS["announcements"]]

    attendance = None
    threshold = 80.0
    if by_key["attendance"]["status"] in {"fresh", "stale"}:
        section = clic["attendance"]
        if isinstance(section.get("barring_threshold_pct"), (int, float)) and 0 < section["barring_threshold_pct"] <= 100:
            threshold = float(section["barring_threshold_pct"])
        attendance = []
        for record in (section.get("records") or [])[:_LIMITS["attendance"]]:
            if not isinstance(record, dict):
                continue
            pct = record.get("current_attendance_pct")
            pct = float(pct) if isinstance(pct, (int, float)) and not isinstance(pct, bool) and 0 <= pct <= 100 else None
            attendance.append({"course": _clean(record.get("course_code"), 24), "component": _clean(record.get("course_component"), 24),
                               "pct": pct, "at_risk": record.get("at_risk") is True})

    return {"lang": lang, "generated": local.strftime("%Y-%m-%d %H:%M"), "today": today.isoformat(),
            "weekday": today.weekday(), "sources": sources, "classes": classes, "unknown_class_days": unknown_class_days,
            "calendar": calendar,
            "announcements": announcements, "attendance": attendance, "threshold": threshold,
            "idle_minutes": int(idle_minutes)}


# ---- rendering -----------------------------------------------------------------------------------

def _e(value):
    return html.escape(str(value), quote=True)


def _json_for_html(data):
    return (json.dumps(data, ensure_ascii=True, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def _sha256(text):
    return base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii")


_ASSETS = {}


def _assets():
    if not _ASSETS:
        here = Path(__file__).resolve().parent
        _ASSETS["css"] = (here / "weekly.css").read_text(encoding="utf-8") + _EXTRA_CSS
        _ASSETS["js"] = (here / "dashboard.mjs").read_text(encoding="utf-8")
    return _ASSETS["css"], _ASSETS["js"]


def content_security_policy(css, js=None):
    script = f"'sha256-{_sha256(js)}'" if js is not None else "'none'"
    return (f"default-src 'none'; script-src {script}; style-src 'sha256-{_sha256(css)}'; img-src 'none'; "
            "connect-src 'none'; font-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def _date_text(t, iso_day, weekday=None):
    y, m, d = (int(p) for p in iso_day.split("-"))
    fmt = t["date_fmt"] if weekday is not None else t["day_fmt"]
    return fmt.format(y=y, month=t["months"][m - 1], d=d, wd=t["weekdays"][weekday] if weekday is not None else "")


def _item_html(t, item, *, with_date=False):
    parts = ["<li>"]
    head = (f"[{item['course']}] " if item.get("course") else "") + item["title"]
    parts.append(f'<span class="item-title">{_e(head)}</span>')
    unverified = t["unverified_event"] if item.get("kind") == "event" else t["unverified"]
    badge = ("badge", t["verified"]) if item.get("verified") else ("badge warn", unverified)
    parts.append(f'<span class="{badge[0]}">{_e(badge[1])}</span>')
    meta = []
    if with_date:
        meta.append(_date_text(t, item["date"]))
    if item.get("time"):
        meta.append(item["time"])
    if item.get("status"):
        meta.append(t["submission"].format(v=item["status"]))
    if meta:
        parts.append(f'<span class="meta">{_e(" · ".join(meta))}</span>')
    if item.get("url"):
        parts.append(f'<a href="{_e(item["url"])}" rel="noopener noreferrer" target="_blank">{_e(t["open"])}</a>')
    parts.append("</li>")
    return "".join(parts)


def _sources_html(t, sources):
    out = [f'<ul class="sources" aria-label="{_e(t["sources"])}">']
    for src in sources:
        status = src["status"] if src["status"] in {"fresh", "stale", "failed", "paused", "missing", "unreadable", "unavailable"} else "unreadable"
        state = t[status]
        when = _when(src.get("synced_at"))
        if when:
            state += " · " + t["updated"].format(time=when)
        out.append(f'<li class="src s-{status}"><span class="src-name">{_e(t["src_" + src["key"]])}</span>'
                   f'<span class="src-state">{_e(state)}</span>')
        if status != "fresh":
            cmd = r".\mmu.cmd resume" if status == "paused" else _FIX[src["key"]]
            out.append(f'<span class="src-fix">{_e(t["run"].format(cmd=cmd))}</span>')
        out.append("</li>")
    out.append("</ul>")
    return "".join(out)


def render_page(model):
    """Return (html, csp). Every cached value is escaped; the embedded JSON cannot close its script element."""
    t = _TEXT[model["lang"] if model.get("lang") in _TEXT else "en"]
    css, js = _assets()
    today_label = _date_text(t, model["today"], model["weekday"])
    out = [f'<!doctype html><html lang="{t["lang"]}"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width,initial-scale=1">'
           '<meta name="referrer" content="no-referrer">'
           f'<title>{_e(t["title"])}</title><style>{css}</style></head><body>'
           f'<header>{_e(t["brand"])} <span>{_e(t["tagline"])}</span></header><main>'
           f'<h1>{_e(today_label)}</h1>'
           f'<p class="lead">{_e(t["as_of"].format(time=model["generated"]))}</p>'
           + _sources_html(t, model["sources"])]

    out.append(f'<section aria-labelledby="h-classes"><h2 id="h-classes">{_e(t["today"])}</h2>')
    if model["classes"] is None:
        out.append(f'<p>{_e(t["no_timetable"])} {_e(t["run"].format(cmd=_FIX["timetable"]))}</p>')
    elif not model["classes"] and not model.get("unknown_class_days"):
        out.append(f'<p>{_e(t["no_classes"])}</p>')
    elif model["classes"]:
        out.append('<ul class="list">')
        for c in model["classes"]:
            detail = " · ".join(v for v in (c["component"], c["room"]) if v)
            out.append(f'<li><span class="item-title">{_e(c["time"] or "?")} · {_e(c["course"] or "?")}</span>'
                       + (f'<span class="meta">{_e(detail)}</span>' if detail else "") + "</li>")
        out.append("</ul>")
    if model.get("unknown_class_days"):
        out.append(f'<p class="badge warn">{_e(t["unknown_days"])}</p>')
    if model["classes"] is not None:
        out.append(f'<p class="note">{_e(t["classes_note"])}</p>')
    out.append("</section>")

    out.append(f'<section aria-labelledby="h-deadlines"><h2 id="h-deadlines">{_e(t["deadlines"])}</h2>')
    if model["calendar"] is None:
        out.append(f'<p>{_e(t["no_deadline_data"])} {_e(t["run"].format(cmd=_FIX["ebwise"]))}</p>')
    else:
        out.append(f'<div class="calnav"><button type="button" id="cal-prev" aria-label="{_e(t["prev"])}">&#8249;</button>'
                   f'<h3 id="cal-label" aria-live="polite">{_e(t["calendar"])}</h3>'
                   f'<button type="button" id="cal-next" aria-label="{_e(t["next"])}">&#8250;</button>'
                   f'<button type="button" id="cal-today">{_e(t["today_btn"])}</button></div>'
                   f'<div id="cal-grid" class="month" role="group" aria-labelledby="cal-label"><p>{_e(t["needs_js"])}</p></div>'
                   '<div id="cal-detail" aria-live="polite"></div>')
        upcoming = [i for i in model["calendar"] if i["date"] >= model["today"]][:_LIMITS["coming_up"]]
        out.append(f'<h3>{_e(t["coming_up"])}</h3>')
        if upcoming:
            out.append('<ul class="list">' + "".join(_item_html(t, i, with_date=True) for i in upcoming) + "</ul>")
        else:
            out.append(f'<p>{_e(t["no_deadlines"])}</p>')
    out.append("</section>")

    out.append(f'<section aria-labelledby="h-ann"><h2 id="h-ann">{_e(t["announcements"])}</h2>')
    if model["announcements"] is None:
        out.append(f'<p>{_e(t["no_announcement_data"])} {_e(t["run"].format(cmd=_FIX["announcements"]))}</p>')
    elif not model["announcements"]:
        out.append(f'<p>{_e(t["no_announcements"])}</p>')
    else:
        out.append('<ul class="list">')
        for a in model["announcements"]:
            head = (f"[{a['course']}] " if a["course"] else "") + a["title"]
            out.append(f'<li><span class="item-title">{_e(head)}</span>'
                       + (f'<span class="badge warn">{_e(t["flagged"])}</span>' if a["flagged"] else "")
                       + (f'<span class="meta">{_e(a["date"])}</span>' if a["date"] else "")
                       + (f'<a href="{_e(a["url"])}" rel="noopener noreferrer" target="_blank">{_e(t["open"])}</a>' if a["url"] else "")
                       + "</li>")
        out.append("</ul>")
    out.append("</section>")

    out.append(f'<section aria-labelledby="h-att"><h2 id="h-att">{_e(t["attendance"])}</h2>')
    if not model["attendance"]:
        out.append(f'<p>{_e(t["no_attendance"])}'
                   + (f' {_e(t["run"].format(cmd=_FIX["attendance"]))}' if model["attendance"] is None else "") + "</p>")
    else:
        threshold = f"{model['threshold']:g}"
        out.append('<ul class="list">')
        for a in model["attendance"]:
            pct = f"{a['pct']:g}%" if a["pct"] is not None else t["attendance_unknown"]
            name = " ".join(v for v in (a["course"], a["component"]) if v) or "?"
            risk = f'<span class="badge risk">{_e(t["at_risk"].format(pct=threshold))}</span>' if a["at_risk"] else ""
            out.append(f'<li><span class="item-title">{_e(name)} · {_e(pct)}</span>{risk}</li>')
        out.append("</ul>")
    out.append("</section></main>")
    out.append(f'<footer class="site-footer"><p>{_e(t["footer"].format(min=model["idle_minutes"]))}</p></footer>')

    if model["calendar"] is not None:
        data = {"today": model["today"], "calendar": model["calendar"], "text": {k: t[k] for k in _JS_KEYS}}
        out.append(f'<script type="application/json" id="mmu-data">{_json_for_html(data)}</script>'
                   f'<script type="module">{js}</script>')
        csp = content_security_policy(css, js)
    else:
        csp = content_security_policy(css)
    out.append("</body></html>")
    return "".join(out), csp


def _error_page(lang="en"):
    t = _TEXT[lang if lang in _TEXT else "en"]
    css, _js = _assets()
    page = (f'<!doctype html><html lang="{t["lang"]}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{_e(t["title"])}</title><style>{css}</style></head><body>'
            f'<header>{_e(t["brand"])}</header><main><p>{_e(t["error_page"])}</p></main></body></html>')
    return page, content_security_policy(css)


# ---- loopback server -----------------------------------------------------------------------------

class _Server(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        # Skip HTTPServer's reverse-DNS lookup of the bind address; nothing here needs a host name.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        pass  # no tracebacks or request details on the console


class _Handler(BaseHTTPRequestHandler):
    server_version = "MMU-Dashboard"
    sys_version = ""
    protocol_version = "HTTP/1.0"
    timeout = 15

    def log_message(self, format, *args):  # noqa: A002 - no access log, ever
        pass

    def version_string(self):
        return "MMU-Dashboard"

    def _security_headers(self, csp=None):
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy", csp or "default-src 'none'; frame-ancestors 'none'")
        self.send_header("Connection", "close")

    def _deny(self, code):
        self.close_connection = True
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self._security_headers()
        self.end_headers()

    def send_error(self, code, message=None, explain=None):
        # Malformed requests and unsupported methods get the same empty response as everything else.
        try:
            self._deny(code)
        except OSError:
            pass

    def _authorized(self):
        server = self.server
        host = (self.headers.get("Host") or "").encode("latin-1", "replace")
        if not hmac.compare_digest(host, server.expected_host.encode("ascii")):
            return 400
        if not hmac.compare_digest(self.path.encode("latin-1", "replace"), server.route.encode("ascii")):
            return 404
        site = (self.headers.get("Sec-Fetch-Site") or "none").lower()
        if site not in {"none", "same-origin"}:
            return 403
        return None

    def _serve(self, with_body):
        denied = self._authorized()
        if denied:
            return self._deny(denied)
        self.server.last_seen = time.monotonic()
        try:
            page, csp = self.server.render()
        except Exception:
            page, csp = _error_page(getattr(self.server, "lang", "en"))
        body = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._security_headers(csp)
        self.end_headers()
        if with_body:
            self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        self._serve(True)

    def do_HEAD(self):  # noqa: N802
        self._serve(False)


def serve(render, *, idle_seconds=IDLE_MINUTES * 60, open_browser=True, announce=None, opener=None,
          stop_event=None, lang="en"):
    """Serve ``render()`` -> (html, csp) at a private loopback URL until idle, stopped or interrupted."""
    server = _Server(("127.0.0.1", 0), _Handler)
    try:
        port = server.server_address[1]
        server.route = "/d/" + secrets.token_urlsafe(32)
        server.expected_host = f"127.0.0.1:{port}"
        server.render = render
        server.lang = lang
        server.timeout = 0.5
        server.last_seen = time.monotonic()
        url = f"http://{server.expected_host}{server.route}"
        if announce:
            announce(url)
        if open_browser:
            (opener or webbrowser.open)(url)
        stop_event = stop_event or threading.Event()
        while not stop_event.is_set():
            if time.monotonic() - server.last_seen >= idle_seconds:
                return "idle_timeout"
            server.handle_request()
        return "stopped"
    finally:
        server.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Open a private, read-only dashboard of the data on this PC.")
    parser.add_argument("--no-open", action="store_true", help="Print the private address without opening a browser.")
    parser.add_argument("--idle-minutes", type=int, default=IDLE_MINUTES, choices=range(1, 121), metavar="1-120")
    args = parser.parse_args(argv)
    try:
        from .snapshot_backend import _require_local_opt_in
        _require_local_opt_in()
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            # The page shows academic data; only a person at this PC's console may open it.
            raise MoodleError("dashboard_interactive_only",
                              "Run .\\mmu.cmd dashboard yourself in a normal PowerShell window.")
        from .account_identity import load_pin
        pin = load_pin()
        lang = _lang()
        render = lambda: render_page(collect(pin=pin, lang=lang, idle_minutes=args.idle_minutes))  # noqa: E731

        def announce(url):
            print("MMU dashboard is running on this PC only (read-only, nothing is synced or saved).", flush=True)
            print(f"  Address: {url}", flush=True)
            print(f"  It stops after {args.idle_minutes} minutes without use. Press Ctrl+C to stop now.", flush=True)

        reason = serve(render, idle_seconds=args.idle_minutes * 60, open_browser=not args.no_open,
                       announce=announce, lang=lang)
        emit({"status": "stopped", "reason": reason})
        return 0
    except KeyboardInterrupt:
        emit({"status": "stopped", "reason": "stopped_by_user"})
        return 0
    except (MoodleError, OSError, ValueError) as exc:
        emit(failure(exc, step="dashboard"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
