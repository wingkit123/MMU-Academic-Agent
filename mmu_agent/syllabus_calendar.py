"""Course syllabus / teaching-plan PDFs as a calendar source.

Flow (all local):
1. Download the course's syllabus or teaching plan PDF from eBwise *inside the dedicated, verified
   browser window* (the same signed-in account the agent is bound to).
2. ``mmu.cmd syllabus-import -PdfPath <file.pdf> -CourseCode MESF6223 -Preview`` shows what was found;
   run it again without ``-Preview`` to save it.
3. ``calendar-sync`` and ``export-ics`` then include the dated / week-based assessments.

Only the parsed assessment rows (label, weight, week/date) are stored, DPAPI-encrypted and bound to
the pinned account. The PDF text itself is not kept. Each row is classified as:
- ``timed``     exact date and time  -> normal timed event
- ``date_only`` date, no time        -> all-day event (.ics) / 08:00 marker (Google Calendar)
- ``week``      "Week 7" only        -> all-day Monday-Friday of that teaching week (needs Week 1 Monday)
- ``undated``   no date or week      -> listed in previews, never written to a calendar
Announcements beat the syllabus: if an announcement gives a date for the same assessment, the
announcement's date is used and the event is updated in place (same stable key).
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .announcement_parser import (
    MYT, _MAJOR_ASSESSMENT_RE, canonical_assessment, extract_dates, extract_time_span,
    load_calendar_config, save_calendar_config, week_monday,
)
from .client import MoodleError
from .local_fs import emit, failure

_FILENAME = "syllabus-v1.bin"
_MAX_PDF_BYTES = 16 * 1024 * 1024
_MAX_COURSES = 40
_COURSE_CODE_RE = re.compile(r"[A-Z]{2,5}\d{3,5}[A-Z]?")
_WEIGHT_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d)?)\s*%")
_WEEK_RE = re.compile(r"\b(?:week|wk|w)\.?\s*(\d{1,2})(?:\s*(?:-|–|to|&|and)\s*(?:week\s*)?(\d{1,2}))?\b", re.IGNORECASE)
_SYLLABUS_ITEM_RE = re.compile(
    r"\b(final\s+exam(?:ination)?|mid[-\s]?(?:term|semester|trimester)(?:\s+(?:exam|test))?|practical\s+test|"
    r"lab(?:oratory)?\s+(?:test|assessment|exercise)|quiz(?:zes)?(?:\s*#?\s*\d+)?|test\s*#?\s*\d+|test\b|"
    r"viva|presentation|demo(?:nstration)?|assignment\s*#?\s*\d*|project(?:\s*#?\s*\d+)?)\b",
    re.IGNORECASE,
)
_HEADER_NOISE_RE = re.compile(
    r"^\s*(?:assessment\s+(?:breakdown|methods?|components?|plan|weightage)|coursework\s*(?:\(|$|\d)|"
    r"total\b|continuous\s+assessment\s*$|clo\b|course\s+learning\s+outcomes?)",
    re.IGNORECASE,
)
_TIMING_RANK = {"timed": 3, "date_only": 2, "week": 1, "undated": 0}


def _canonical(label):
    canonical = canonical_assessment(label)
    if canonical:
        return canonical
    m = re.search(r"\b(assignment|project)\s*#?\s*(\d{1,2})?\b", label, re.IGNORECASE)
    if m:
        return m.group(1).lower() + (f"-{int(m.group(2))}" if m.group(2) else "")
    return None


def _clean_label(text, match):
    label = text[match.start():match.end()].strip(" :-")
    label = re.sub(r"\s+", " ", label)
    return label[:1].upper() + label[1:]


def parse_syllabus_text(text, *, ref_date=None):
    """Extract assessment rows from syllabus text. Pure function; returns a list of dict rows.

    Handles rows on one line ("Quiz 1 10% Week 4", "Week 7: Mid-term Test (20%)", "Test 2 - 12/12/2026 2pm")
    and table cells that a PDF extractor split onto the next one or two lines.
    """
    lines = [re.sub(r"\s+", " ", line).strip() for line in (text or "").replace("\r", "\n").split("\n")]
    lines = [line for line in lines if line]
    rows = {}
    for index, line in enumerate(lines):
        if _HEADER_NOISE_RE.match(line):
            continue
        match = _SYLLABUS_ITEM_RE.search(line)
        if not match:
            continue
        label = _clean_label(line, match)
        canonical = _canonical(label)
        if not canonical:
            continue
        # Look ahead for split table cells (week/date/weight) that carry no other assessment name.
        context = line
        for extra in lines[index + 1:index + 3]:
            if _SYLLABUS_ITEM_RE.search(extra) or _HEADER_NOISE_RE.match(extra):
                break
            if _WEEK_RE.search(extra) or _WEIGHT_RE.search(extra) or extract_dates(extra, ref_date=ref_date):
                context += " " + extra
        weight = _WEIGHT_RE.search(context)
        dates = extract_dates(context, ref_date=ref_date)
        week = _WEEK_RE.search(context)
        row = {"canonical": canonical, "label": label, "weight": f"{weight.group(1)}%" if weight else None}
        if dates:
            event_date = dates[0][2]
            span = extract_time_span(context, default_duration_minutes=120 if _MAJOR_ASSESSMENT_RE.search(label) else 60)
            row.update(timing="timed" if span else "date_only", event_date=event_date.isoformat(), week=None)
            if span:
                row.update(start=f"{span[0][0]:02d}:{span[0][1]:02d}", end=f"{span[1][0]:02d}:{span[1][1]:02d}")
        elif week and 1 <= int(week.group(1)) <= 20:
            row.update(timing="week", event_date=None, week=int(week.group(1)),
                       week_end=int(week.group(2)) if week.group(2) and int(week.group(2)) >= int(week.group(1)) else None)
        else:
            row.update(timing="undated", event_date=None, week=None)
        previous = rows.get(canonical)
        if previous is None or _TIMING_RANK[row["timing"]] > _TIMING_RANK[previous["timing"]]:
            if previous and not row["weight"]:
                row["weight"] = previous["weight"]
            rows[canonical] = row
        elif previous and not previous["weight"] and row["weight"]:
            previous["weight"] = row["weight"]
    return list(rows.values())


def rows_to_notices(course_code, rows, *, course_id, course_name, week1_monday, config=None, imported_at=0):
    """Turn stored syllabus rows into notices with the same shape as announcement notices."""
    notices, undated = [], []
    for row in rows:
        common = {
            "discussion_id": None, "course_id": course_id, "course_name": course_name,
            "forum_name": "Syllabus", "source": "syllabus", "source_title": f"{course_code} syllabus",
            "source_url": "", "excerpt": "", "confidence": "medium", "posted_at": imported_at,
            "weight": row.get("weight"), "stable_key": f"{course_id}:{row['canonical']}",
            "reminder_days": [14, 7, 3, 1] if _MAJOR_ASSESSMENT_RE.search(row["label"]) else [7, 3, 1],
            "slug": row["canonical"],
        }
        if row["timing"] in {"timed", "date_only"}:
            day = date.fromisoformat(row["event_date"])
            if row["timing"] == "timed":
                sh, sm = map(int, row["start"].split(":"))
                eh, em = map(int, row["end"].split(":"))
            else:
                sh, sm, eh, em = 8, 0, 8, 30
            start = datetime(day.year, day.month, day.day, sh, sm, tzinfo=MYT)
            end = datetime(day.year, day.month, day.day, eh, em, tzinfo=MYT)
            notices.append({**common, "category": "assessment", "title": row["label"], "timing": row["timing"],
                            "event_date": day.isoformat(), "week_num": None,
                            "start_epoch": int(start.timestamp()), "end_epoch": int(end.timestamp())})
        elif row["timing"] == "week":
            monday = week_monday(week1_monday, row["week"], config=config) if week1_monday else None
            if monday is None:
                undated.append({"course_id": course_id, "course_name": course_name, "title": row["label"],
                                "source": "syllabus", "reason": "week1_unknown", "week": row["week"]})
                continue
            friday = monday + timedelta(days=4)
            weeks = f"Week {row['week']}" + (f"-{row['week_end']}" if row.get("week_end") else "")
            start = datetime(monday.year, monday.month, monday.day, 8, 0, tzinfo=MYT)
            notices.append({**common, "category": "assessment_week", "timing": "week",
                            "title": f"{row['label']} ({weeks}, {monday.strftime('%m/%d')}–{friday.strftime('%m/%d')})",
                            "event_date": monday.isoformat(), "week_num": row["week"],
                            "start_epoch": int(start.timestamp()), "end_epoch": int((start + timedelta(minutes=30)).timestamp())})
        else:
            undated.append({"course_id": course_id, "course_name": course_name, "title": row["label"],
                            "source": "syllabus", "reason": "no_date_or_week"})
    return notices, undated


def merge_notices(announcement_notices, syllabus_notices, *, outlook_notices=None):
    """Merge notices with priority: eBwise announcements > Outlook academic emails > syllabus."""
    taken = {n.get("stable_key") for n in announcement_notices if n.get("stable_key")}
    taken |= {
        (n.get("course_id"), canonical_assessment(n.get("title")))
        for n in announcement_notices
        if canonical_assessment(n.get("title"))
    }
    taken_day_cat = {
        (n.get("course_id"), n.get("event_date"), n.get("category"))
        for n in announcement_notices
        if n.get("course_id") is not None and n.get("event_date")
    }
    merged = list(announcement_notices)
    for notice in outlook_notices or []:
        key = notice.get("stable_key")
        canon = canonical_assessment(notice.get("title")) or canonical_assessment(notice.get("source_title"))
        day_cat = (notice.get("course_id"), notice.get("event_date"), notice.get("category"))
        if (key and key in taken) or (canon and (notice.get("course_id"), canon) in taken) or day_cat in taken_day_cat:
            continue
        merged.append(notice)
        if key:
            taken.add(key)
        if canon:
            taken.add((notice.get("course_id"), canon))
        if notice.get("course_id") is not None and notice.get("event_date"):
            taken_day_cat.add(day_cat)
    for notice in syllabus_notices:
        key = notice["stable_key"]
        course_id, canonical = key.split(":", 1)
        if key in taken or (notice["course_id"], canonical) in taken:
            continue
        merged.append(notice)
    merged.sort(key=lambda n: (n["start_epoch"], str(n.get("discussion_id") or ""), n.get("slug", "")))
    return merged


# ---- encrypted local store -------------------------------------------------------------------

def _entropy(account):
    from .account_identity import canonical_user_id
    return f"MMU syllabus rows v1:{canonical_user_id(account)}".encode("ascii")


def _valid_store(data):
    if not isinstance(data, dict) or len(data) > _MAX_COURSES:
        return False
    for code, entry in data.items():
        if not isinstance(code, str) or not _COURSE_CODE_RE.fullmatch(code):
            return False
        if not isinstance(entry, dict) or set(entry) != {"imported_at", "sha256", "rows"}:
            return False
        if type(entry["imported_at"]) is not int or not isinstance(entry["rows"], list) or len(entry["rows"]) > 60:
            return False
        if not isinstance(entry["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            return False
        for row in entry["rows"]:
            if not isinstance(row, dict) or row.get("timing") not in _TIMING_RANK or not isinstance(row.get("label"), str):
                return False
    return True


def load_store(account):
    import win32crypt
    from .snapshot_store import _check_acl, _private_directory, _user_sid
    try:
        directory = _private_directory(create=False)
    except FileNotFoundError:
        return {}
    path = directory / _FILENAME
    if not path.is_file():
        return {}
    _check_acl(path, _user_sid())
    try:
        _, raw = win32crypt.CryptUnprotectData(path.read_bytes()[:4_000_000], _entropy(account), None, None, 1)
        data = json.loads(raw)
    except Exception:
        raise ValueError("syllabus_cache_invalid") from None
    if not _valid_store(data):
        raise ValueError("syllabus_cache_invalid")
    return data


def save_store(account, data):
    import win32crypt
    from .snapshot_store import _private_directory, _read_snapshot, _replace_encrypted, _write_lock
    if not _valid_store(data):
        raise ValueError("syllabus_cache_invalid")
    directory = _private_directory()
    with _write_lock(directory):
        if _read_snapshot(account)["paused"]:
            raise ValueError("snapshot_paused")
        blob = win32crypt.CryptProtectData(json.dumps(data, ensure_ascii=False).encode("utf-8"),
                                           "MMU syllabus rows", _entropy(account), None, None, 1)
        _replace_encrypted(directory, blob, filename=_FILENAME)


def load_syllabus_notices(account, *, week1_monday, snapshot, config=None):
    """Syllabus notices for courses still in the snapshot; returns (notices, undated)."""
    try:
        store = load_store(account)
    except (ValueError, OSError):
        return [], [{"source": "syllabus", "reason": "syllabus_cache_invalid", "title": "", "course_name": ""}]
    by_code = {}
    for course in (snapshot or {}).get("courses", []):
        name = str(course.get("name") or "")
        code = name.split("-", 1)[0].strip().upper()
        by_code[code] = (course.get("id"), name)
    wk1 = date.fromisoformat(week1_monday) if isinstance(week1_monday, str) else week1_monday
    notices, undated = [], []
    for code, entry in store.items():
        if code not in by_code:
            continue  # course no longer active
        course_id, course_name = by_code[code]
        n, u = rows_to_notices(code, entry["rows"], course_id=course_id, course_name=course_name,
                               week1_monday=wk1, config=config, imported_at=entry["imported_at"])
        notices += n
        undated += u
    return notices, undated


# ---- PDF text extraction ---------------------------------------------------------------------

def _read_pdf_text(path):
    pdf = Path(path).expanduser()
    if pdf.suffix.lower() != ".pdf":
        raise MoodleError("invalid_arguments", "Only .pdf files can be imported.")
    if pdf.is_symlink() or not pdf.is_file():
        raise MoodleError("invalid_arguments", "PDF file not found.")
    data = pdf.read_bytes()[:_MAX_PDF_BYTES + 1]
    if len(data) > _MAX_PDF_BYTES:
        raise MoodleError("pdf_too_large", "The PDF is larger than 16 MB.")
    if not data.startswith(b"%PDF-"):
        raise MoodleError("invalid_pdf", "The file is not a PDF.")
    try:
        process = subprocess.run([sys.executable, "-I", "-m", "mmu_agent.pdf_extract", "--max-bytes", str(_MAX_PDF_BYTES)],
                                 input=data, capture_output=True, timeout=60, check=False)
    except subprocess.TimeoutExpired:
        raise MoodleError("pdf_timeout", "PDF extraction timed out.") from None
    try:
        result = json.loads(process.stdout)
    except ValueError:
        raise MoodleError("invalid_pdf", "The PDF could not be read.") from None
    if not isinstance(result, dict):
        raise MoodleError("invalid_pdf", "The PDF extractor returned an invalid response.")
    if result.get("status") != "parsed":
        raise MoodleError(result.get("status") if result.get("status") in {
            "invalid_pdf", "encrypted_pdf", "page_limit_exceeded", "text_limit_exceeded", "no_text", "parser_not_installed"
        } else "invalid_pdf", "The PDF has no extractable text." if result.get("status") == "no_text" else "The PDF could not be read.")
    if not isinstance(result.get("text"), str):
        raise MoodleError("invalid_pdf", "The PDF extractor returned invalid text.")
    return data, result["text"]


def import_syllabus(pdf_path, course_code, *, dry_run=False, now=None):
    from .account_identity import load_pin
    from .snapshot_backend import _require_local_opt_in
    _require_local_opt_in()
    code = (course_code or "").strip().upper()
    if not _COURSE_CODE_RE.fullmatch(code):
        raise MoodleError("invalid_arguments", "Course code must look like MESF6223 or CDS1014.")
    now = int(time.time()) if now is None else now
    pin = load_pin()
    data, text = _read_pdf_text(pdf_path)
    rows = parse_syllabus_text(text, ref_date=datetime.fromtimestamp(now, tz=MYT).date())
    counts = {name: sum(1 for r in rows if r["timing"] == name) for name in _TIMING_RANK}
    result = {"status": "dry_run" if dry_run else "saved", "course_code": code, "rows_found": len(rows),
              "by_timing": counts, "writes_performed": 0 if dry_run else 1,
              "rows": [{k: r.get(k) for k in ("label", "timing", "event_date", "week", "weight")} for r in rows]}
    if not rows:
        result["hint"] = "No assessment rows were recognised. Check the PDF is the syllabus / teaching plan with an assessment table."
    if dry_run:
        return result
    store = load_store(pin)
    store[code] = {"imported_at": now, "sha256": hashlib.sha256(data).hexdigest(), "rows": rows}
    save_store(pin, store)
    if counts["week"] and not load_calendar_config().get("week1_monday"):
        result["hint"] = ("Week-based rows need the trimester's Week 1 Monday. It is guessed from announcements; "
                          "to set it yourself run: mmu.cmd set-week1 -Week1Monday YYYY-MM-DD")
    return result


def list_syllabi():
    from .account_identity import load_pin
    from .snapshot_backend import _require_local_opt_in
    _require_local_opt_in()
    store = load_store(load_pin())
    return {"status": "ok", "courses": [{"course_code": code, "imported_at": entry["imported_at"],
                                         "rows": len(entry["rows"])} for code, entry in sorted(store.items())]}


def remove_syllabus(course_code):
    from .account_identity import load_pin
    from .snapshot_backend import _require_local_opt_in
    _require_local_opt_in()
    pin = load_pin()
    store = load_store(pin)
    removed = store.pop((course_code or "").strip().upper(), None) is not None
    if removed:
        save_store(pin, store)
    return {"status": "removed" if removed else "not_found"}


def set_week1(value):
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise MoodleError("invalid_arguments", "Use the date format YYYY-MM-DD.") from None
    monday = day - timedelta(days=day.weekday())
    config = load_calendar_config()
    config["week1_monday"] = monday.isoformat()
    save_calendar_config(config)
    return {"status": "saved", "week1_monday": monday.isoformat(), "adjusted_to_monday": monday != day}


def set_language(value):
    """Language for calendar event text and Windows notifications: zh or en (default follows Windows)."""
    from .calendar_sync import calendar_language
    lang = (value or "").strip().lower()
    if lang not in {"zh", "en"}:
        raise MoodleError("invalid_arguments", "Use zh or en.")
    config = load_calendar_config()
    previous = calendar_language(config)
    config["language"] = lang
    save_calendar_config(config)
    result = {"status": "saved", "language": lang}
    if previous != lang:
        result["note"] = ("Calendar events already written keep their old text until they are next updated. "
                          "Class series (calendar-sync -Timetable) will stop with timetable_update_requires_review "
                          "once; run .\\mmu.cmd calendar-sync -AcceptTimetable to continue.")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("--pdf", required=True)
    imp.add_argument("--course", required=True)
    imp.add_argument("--dry-run", action="store_true")
    sub.add_parser("list")
    rem = sub.add_parser("remove")
    rem.add_argument("--course", required=True)
    wk = sub.add_parser("set-week1")
    wk.add_argument("--date", required=True)
    lang = sub.add_parser("set-language")
    lang.add_argument("--language", required=True, choices=("zh", "en"))
    args = parser.parse_args(argv)
    try:
        if args.action == "import":
            emit(import_syllabus(args.pdf, args.course, dry_run=args.dry_run))
        elif args.action == "list":
            emit(list_syllabi())
        elif args.action == "remove":
            emit(remove_syllabus(args.course))
        elif args.action == "set-language":
            emit(set_language(args.language))
        else:
            emit(set_week1(args.date))
        return 0
    except (MoodleError, OSError, ValueError) as exc:
        emit(failure(exc, step=f"syllabus-{args.action}"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
