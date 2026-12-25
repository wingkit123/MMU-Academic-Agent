"""Deterministic parser for academic weeks, quizzes/exams, blended weeks, and class changes in Moodle announcements."""
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from .ego_runtime import runtime_dir
from .local_fs import atomic_replace

MYT = timezone(timedelta(hours=8))

_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_MONTH_PAT = "|".join(sorted(_MONTHS.keys(), key=len, reverse=True))
_DATE_NAMED_RE = re.compile(
    rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<month>{_MONTH_PAT})\b(?:\s*,?\s*(?P<year>20\d{{2}}))?",
    re.IGNORECASE,
)
_DATE_MDY_NAMED_RE = re.compile(
    rf"\b(?P<month>{_MONTH_PAT})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?:\s*,\s*(?P<year>20\d{{2}})|\s+(?P<year2>20\d{{2}}))?",
    re.IGNORECASE,
)
_DATE_DMY_NUM_RE = re.compile(
    r"(?<!\d)(?P<day>\d{1,2})[/.](?P<month>\d{1,2})(?:[/.](?P<year>20\d{2}))?(?!\d)"
)
_DATE_ISO_RE = re.compile(r"\b(?P<year>20\d{2})-(?P<month>\d{2})-(?P<day>\d{2})\b")

_TIME_RANGE_RE = re.compile(
    r"\b(?P<sh>\d{1,2})(?:[:.](?P<sm>\d{2}))?\s*(?P<sap>am|pm)?\s*[-–—to]+\s*"
    r"(?P<eh>\d{1,2})(?:[:.](?P<em2>\d{2}))?\s*(?P<eap>am|pm)\b",
    re.IGNORECASE,
)
_TIME_RANGE_24H_RE = re.compile(
    r"\b(?P<sh>[01]?\d|2[0-3]):(?P<sm>[0-5]\d)\s*[-–—]\s*(?P<eh>[01]?\d|2[0-3]):(?P<em2>[0-5]\d)\b",
)
_TIME_SINGLE_RE = re.compile(
    r"\b(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ap>am|pm)\b",
    re.IGNORECASE,
)

_WEEK_NUM_RE = re.compile(r"\bweeks?\s*(?P<w>\d{1,2})\b", re.IGNORECASE)
_WEEK_LIST_RE = re.compile(
    r"\bweeks?\s+(?P<nums>\d{1,2}(?:\s*(?:,|and|&)\s*(?:week\s*)?\d{1,2})*)\b",
    re.IGNORECASE,
)

_POST_HEADER_RE = re.compile(
    r"^by\s+\[[^\]]+\]\([^)]+\)\s*-\s*[A-Za-z]+,\s*\d{1,2}\s+[A-Za-z]+\s+20\d{2},\s*\d{1,2}:\d{2}\s*(?:AM|PM)\s*$",
    re.IGNORECASE,
)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
_URL_RE = re.compile(r"https?://\S+")

_ASSESSMENT_RE = re.compile(
    r"\b(final\s+exam(?:ination)?|mid[-\s]?term(?:\s+(?:exam|test))?|practical\s+test|"
    r"lab\s+(?:exercise|test|assessment)|quiz(?:\s*\d+)?|test(?:\s*\d+)?|exam(?:ination)?|"
    r"viva|presentation|demo)\b",
    re.IGNORECASE,
)
_BLENDED_RE = re.compile(r"\bblended\s+learning\b", re.IGNORECASE)
_CLASS_CHANGE_RE = re.compile(
    r"\b(replacement(?:\s+for|\s+(?:class(?:es)?|lecture|tutorial|lab|session))|"
    r"(?:class(?:es)?|lecture|tutorial|lab|session)\s+replacement|"
    r"online\s+(?:class(?:es)?|teaching|learning|lecture|tutorial|session|mode|t\s*&\s*l)|"
    r"(?:conducted|held|moved|switched|changed)\s+online|"
    r"reschedul(?:e|ed|ing)|cancel(?:led|ed)?)\b",
    re.IGNORECASE,
)
_NOISE_LINE_RE = re.compile(
    r"\b(no\s+replacement\s+for|medical\s+certificate|within\s+\d+\s+days|barring\s+policy|"
    r"will\s+start\s+on\s+week\s+1|commence\s+from\s+week\s+2|consultation\s+hours|"
    r"all\s+classes\s+are\s+by\s+default)\b",
    re.IGNORECASE,
)
_MAJOR_ASSESSMENT_RE = re.compile(
    r"\b(final\s+exam|mid[-\s]?term|test|exam|project|capstone|viva)\b",
    re.IGNORECASE,
)
_SECTION_TOKEN_RE = re.compile(r"\b(?:TC|TT|TL|TM)\d+[A-Z]?\b|\bCY\d+\b", re.IGNORECASE)
_ALL_SECTIONS_RE = re.compile(r"\b(?:all\s+sections?|across\s+all\s+sections?|all\s+students?)\b", re.IGNORECASE)
_MEETING_URL_RE = re.compile(
    r"https?://(?:teams\.microsoft\.com/\S+|meet\.google\.com/\S+|[a-z0-9.-]*zoom\.us/\S+|ebwise\.mmu\.edu\.my/mod/page/view\.php\?id=\d+)",
    re.IGNORECASE,
)


_RESULT_LINE_RE = re.compile(
    r"\b(results?|marks?|grades?|graded|feedback|solutions?|answer\s+scheme|answers?\s+(?:are|will)|scores?)\b",
    re.IGNORECASE,
)
_ADMIN_REQUEST_LINE_RE = re.compile(
    r"\b(?:(?:timetable|exam(?:ination)?|schedule)\s+clash(?:es)?|clash(?:es)?\s+with\s+(?:the\s+)?(?:exam(?:ination)?|test))\b"
    r"|\b(?:kindly|please)\s+(?:email|contact|notify|inform|reach\s+out\s+to)\b[^.\n]*\b(?:by(?:\s+or\s+before)?|before|no\s+later\s+than)\b",
    re.IGNORECASE,
)
_DETAIL_FIELD_RE = re.compile(
    r"^\s*[-*•]?\s*(?:time|mode|venue|location|room)\s*[:\-]\s*.+",
    re.IGNORECASE,
)
_TIME_FIELD_RE = re.compile(
    r"^\s*[-*•]?\s*time\s*[:\-]\s*(.+)",
    re.IGNORECASE,
)
_RESCHEDULE_TO_RE = re.compile(
    r"\b(?:postponed|rescheduled|moved|shifted|changed|brought\s+forward|replaced)\b[^.\n]*?\b(?:to|until|on)\b",
    re.IGNORECASE,
)
_CANONICAL_PATTERNS = (
    ("final-exam", re.compile(r"\bfinal\s+(?:exam(?:ination)?|test|assessment)\b", re.IGNORECASE)),
    ("midterm", re.compile(r"\bmid[-\s]?(?:term|semester|trimester)(?:\s+(?:exam(?:ination)?|test))?\b", re.IGNORECASE)),
    ("practical-test", re.compile(r"\bpractical\s+test\b", re.IGNORECASE)),
    ("lab-test", re.compile(r"\blab(?:oratory)?\s+(?:test|assessment)\b", re.IGNORECASE)),
    ("lab-exercise", re.compile(r"\blab(?:oratory)?\s+exercise\b", re.IGNORECASE)),
    ("quiz", re.compile(r"\bquiz\b", re.IGNORECASE)),
    ("test", re.compile(r"\btest\b", re.IGNORECASE)),
    ("viva", re.compile(r"\bviva\b", re.IGNORECASE)),
    ("presentation", re.compile(r"\bpresentation\b", re.IGNORECASE)),
    ("demo", re.compile(r"\bdemo(?:nstration)?\b", re.IGNORECASE)),
    ("exam", re.compile(r"\bexam(?:ination)?\b", re.IGNORECASE)),
)
_ORDINAL_RE = re.compile(r"\b(?:no\.?\s*|#\s*)?(\d{1,2}|i{1,3}|iv|v)\b", re.IGNORECASE)
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}


def canonical_assessment(label):
    """Map 'Quiz 1', 'QUIZ #1', 'Mid-Term Test' ... to a stable id like 'quiz-1' / 'midterm' (or None)."""
    if not label:
        return None
    for name, pattern in _CANONICAL_PATTERNS:
        m = pattern.search(label)
        if not m:
            continue
        tail = label[m.end():m.end() + 8]
        number = _ORDINAL_RE.match(tail.strip(" :-#"))
        if number and name not in {"final-exam", "midterm"}:
            raw = number.group(1).lower()
            value = _ROMAN.get(raw) or (int(raw) if raw.isdigit() else None)
            if value and 1 <= value <= 20:
                return f"{name}-{value}"
        return name
    return None


def resolve_corrections(notices):
    """Merge explicit, unambiguous corrections while retaining separately announced assessments."""
    groups = {}
    for notice in notices:
        if notice.get("category") not in {"assessment", "assessment_week"}:
            continue
        canonical = canonical_assessment(notice.get("title")) or canonical_assessment(notice.get("source_title"))
        if canonical:
            groups.setdefault((notice.get("course_id"), canonical), []).append(notice)
    dropped = set()
    for (course_id, canonical), group in groups.items():
        if len(group) > 1:
            sections = [{m.group(0).upper() for m in _SECTION_TOKEN_RE.finditer(
                " ".join(str(n.get(k) or "") for k in ("title", "source_title", "forum_name", "excerpt")))} for n in group]
            newest_notice = max(group, key=lambda n: n.get("posted_at") or 0)
            correction_text = " ".join(str(newest_notice.get(k) or "") for k in ("title", "source_title", "excerpt"))
            explicit = re.search(r"\b(?:postponed|rescheduled|moved|shifted|changed|correction|corrected)\b", correction_text, re.I)
            if len(group) != 2 or not explicit or any(s != sections[0] for s in sections) or not re.search(r"-\d+$", canonical):
                for notice in group:
                    notice["review_required"] = True
                continue
        newest = max(n.get("posted_at") or 0 for n in group)
        keep = [n for n in group if (n.get("posted_at") or 0) == newest]
        if len(group) > 1 and len(keep) != 1:
            for notice in group:
                notice["review_required"] = True
            continue
        older = [n for n in group if (n.get("posted_at") or 0) != newest]
        for n in older:
            dropped.add(id(n))
        if len(keep) == 1 and re.search(r"-\d+$", canonical):
            kept = keep[0]
            kept["stable_key"] = f"{course_id}:{canonical}"
            kept["legacy_keys"] = sorted({legacy_notice_key(n) for n in group})
            if older:
                kept["supersedes"] = sorted({n.get("discussion_id") for n in older if n.get("discussion_id") is not None})
        elif len(group) == 1:
            keep[0]["legacy_keys"] = [f"{course_id}:{canonical}"]
    return [n for n in notices if id(n) not in dropped]


def legacy_notice_key(notice):
    date_compact = (notice.get("event_date") or "").replace("-", "")
    return f"{notice.get('discussion_id')}:{notice.get('slug', 'notice')}:{date_compact}"


def _course_code_upper(course_name):
    if not isinstance(course_name, str) or not course_name.strip():
        return ""
    return course_name.strip().split("-", 1)[0].strip().upper()


def load_section_profile():
    """Load optional local section whitelist from %LOCALAPPDATA%\\MMU-Academic-Agent\\runtime\\sections-*.json."""
    try:
        base = runtime_dir(create=False)
    except Exception:
        return {}
    if not base.is_dir():
        return {}
    candidates = sorted(base.glob("sections-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    plain = base / "sections.json"
    if plain.is_file():
        candidates.append(plain)
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        courses = data.get("courses") if isinstance(data, dict) else None
        if not isinstance(courses, dict):
            continue
        out = {}
        for code, entry in courses.items():
            if not isinstance(code, str) or not isinstance(entry, dict):
                continue
            tokens = set()
            for key in ("lecture", "tutorial"):
                val = entry.get(key)
                if isinstance(val, str) and val.strip():
                    tokens.add(val.strip().upper())
            for val in entry.get("sections") or []:
                if isinstance(val, str) and val.strip():
                    tokens.add(val.strip().upper())
            if tokens:
                out[code.strip().upper()] = tokens
        if out:
            return out
    return {}


_LEADING_SECTION_RE = re.compile(r"^\s*[-*•]?\s*((?:(?:TC|TT|TL|TM)\d+[A-Z]?|CY\d+)(?:\s*(?:,|/|and|&)\s*(?:(?:TC|TT|TL|TM)\d+[A-Z]?|CY\d+))*)\s*[:\-]", re.IGNORECASE)


def matches_section(text, course_name, sections_map):
    """Return True if text applies to the user's enrolled section(s) or to all sections."""
    if not sections_map:
        return True
    allowed = sections_map.get(_course_code_upper(course_name))
    if not allowed:
        return True
    if not text or _ALL_SECTIONS_RE.search(text):
        return True
    lead = _LEADING_SECTION_RE.match(text)
    scope = lead.group(1) if lead else text
    tokens = {m.group(0).upper() for m in _SECTION_TOKEN_RE.finditer(scope)}
    if not tokens:
        return True
    return bool(tokens & allowed)


def extract_meeting_url(raw_text):
    """Extract the first Teams/Meet/Zoom/eBwise online-class URL from raw markdown or text."""
    if not raw_text:
        return None
    m = _MEETING_URL_RE.search(raw_text)
    if not m:
        return None
    return m.group(0).rstrip(")>.,;\"'")


def _calendar_config_path():
    return runtime_dir() / "academic-calendar.json"


def load_calendar_config():
    """Load optional user-configured academic week anchor (e.g., week1_monday)."""
    path = _calendar_config_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_calendar_config(config):
    path = _calendar_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    atomic_replace(tmp, path)


def clean_announcement_body(body_markdown, title=""):
    """Strip Moodle author/posted-date header, permalink/reply footer, and unwrap markdown links."""
    if not body_markdown:
        return ""
    text = body_markdown.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    # Remove trailing Moodle [Permalink](...) / [Reply](...) blocks
    text = re.sub(r"\n\[\s*(?:Permalink|Reply|Edit|Delete|Split)\s*\]\([^)]+\)", "", text, flags=re.IGNORECASE)
    lines = []
    for raw_line in text.splitlines():
        s = raw_line.strip()
        if not s:
            lines.append("")
            continue
        if _POST_HEADER_RE.match(s):
            continue
        if not lines and title and s.lower() == title.strip().lower():
            continue
        # Unwrap markdown links so "[Lab](url) exercise" becomes "Lab exercise"
        s = _MD_LINK_RE.sub(lambda m: m.group(1), s)
        lines.append(s)

    # Rejoin broken single-bullet lines ("-\nWeek: Week 4" -> "- Week: Week 4")
    merged = []
    i = 0
    while i < len(lines):
        cur = lines[i]
        if cur in ("-", "*", "•") and i + 1 < len(lines) and lines[i + 1]:
            merged.append(f"- {lines[i + 1]}")
            i += 2
            continue
        merged.append(cur)
        i += 1
    return "\n".join(merged).strip()


def _safe_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _resolve_year(month, day, ref_date):
    """Resolve missing year relative to the announcement post date."""
    if ref_date is None:
        return date.today().year
    candidate = _safe_date(ref_date.year, month, day)
    if candidate is None:
        return ref_date.year
    # If a Nov/Dec announcement refers to Jan/Feb/Mar without a year, roll into next year.
    if (ref_date - candidate).days > 180:
        return ref_date.year + 1
    return ref_date.year


def extract_dates(text, ref_date=None):
    """Return list of (start_pos, end_pos, date_obj, has_explicit_year) from text."""
    # Mask URLs so query params/IDs don't look like dates
    scrubbed = _URL_RE.sub(lambda m: " " * len(m.group(0)), text)
    found = []
    occupied = []

    def _overlaps(a, b):
        return any(not (b <= s or a >= e) for s, e in occupied)

    for regex in (_DATE_ISO_RE, _DATE_NAMED_RE, _DATE_MDY_NAMED_RE, _DATE_DMY_NUM_RE):
        for m in regex.finditer(scrubbed):
            if _overlaps(m.start(), m.end()):
                continue
            gd = m.groupdict()
            day = int(gd["day"])
            month_raw = gd["month"]
            month = int(month_raw) if month_raw.isdigit() else _MONTHS[month_raw.lower()]
            year_raw = gd.get("year") or gd.get("year2")
            has_year = bool(year_raw)
            year = int(year_raw) if has_year else _resolve_year(month, day, ref_date)
            dt = _safe_date(year, month, day)
            if dt is None:
                continue
            # Reject likely fractional scores like "1/2" or "2/3" unless month >= 1 and realistic
            if regex is _DATE_DMY_NUM_RE and not has_year and day <= 5 and month <= 5:
                # Require nearby weekday or date context if ambiguous small numbers
                ctx = scrubbed[max(0, m.start() - 24):min(len(scrubbed), m.end() + 24)].lower()
                if not re.search(r"\b(mon|tue|wed|thu|fri|sat|sun|week|by|on|date|deadline|due)\b", ctx):
                    continue
            found.append((m.start(), m.end(), dt, has_year))
            occupied.append((m.start(), m.end()))

    found.sort(key=lambda x: x[0])
    return found


def _to_24h(hour, minute, ampm):
    h = int(hour)
    m = int(minute or 0)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    if ampm:
        ap = ampm.lower()
        if h == 12:
            h = 0 if ap == "am" else 12
        elif ap == "pm" and h < 12:
            h += 12
    return (h, m)


def extract_time_span(text, default_duration_minutes=90):
    """Extract (start_hm, end_hm) tuple of (hour, minute) or None."""
    m = _TIME_RANGE_RE.search(text)
    if m:
        eap = m.group("eap").lower()
        sap = (m.group("sap") or "").lower()
        sh_raw = int(m.group("sh"))
        eh_raw = int(m.group("eh"))
        if not sap:
            # Heuristic: "10:00 - 2:00pm" -> 10am-2pm; "6 - 8pm" -> 6pm-8pm
            sap = "am" if (eap == "pm" and sh_raw > eh_raw and sh_raw != 12) else eap
        start_hm = _to_24h(sh_raw, m.group("sm"), sap)
        end_hm = _to_24h(eh_raw, m.group("em2"), eap)
        if start_hm and end_hm:
            if (end_hm[0] * 60 + end_hm[1]) > (start_hm[0] * 60 + start_hm[1]):
                return start_hm, end_hm

    m24 = _TIME_RANGE_24H_RE.search(text)
    if m24:
        start_hm = (int(m24.group("sh")), int(m24.group("sm")))
        end_hm = (int(m24.group("eh")), int(m24.group("em2")))
        if (end_hm[0] * 60 + end_hm[1]) > (start_hm[0] * 60 + start_hm[1]):
            return start_hm, end_hm

    m2 = _TIME_SINGLE_RE.search(text)
    if m2:
        start_hm = _to_24h(m2.group("h"), m2.group("m"), m2.group("ap"))
        if start_hm:
            total = start_hm[0] * 60 + start_hm[1] + default_duration_minutes
            end_hm = (min(23, total // 60), total % 60 if total < 24 * 60 else 59)
            return start_hm, end_hm
    return None


def _monday_of(d):
    return d - timedelta(days=d.weekday())


def _infer_week1_from_clic(clic_data, cfg):
    """Infer Week 1 Monday from CLiC class_schedule/attendance metadata or term config."""
    if not isinstance(clic_data, dict):
        return None
    schedule = clic_data.get("class_schedule") or {}
    attendance = clic_data.get("attendance") or {}
    for key in ("week1_monday", "term_start_date"):
        raw = schedule.get(key) or clic_data.get(key)
        if isinstance(raw, str):
            try:
                return _monday_of(date.fromisoformat(raw.strip()))
            except ValueError:
                pass

    term_str = str(schedule.get("term") or attendance.get("term") or "")
    term_map = cfg.get("term_week1_map") if isinstance(cfg.get("term_week1_map"), dict) else {}
    m_code = re.search(r"\b(\d{4})\b", term_str)
    if m_code and m_code.group(1) in term_map:
        try:
            return _monday_of(date.fromisoformat(str(term_map[m_code.group(1)]).strip()))
        except ValueError:
            pass

    # If CLiC class_schedule contains concrete dates (e.g. "Monday, November 9") within the
    # starting month/year of the Trimester (days 1-14), anchor Week 1 Monday to the earliest date.
    m_trimester = re.search(
        r"Trimester\s+([A-Za-z]+)(?:/[A-Za-z]+)?\s+(\d{4})",
        term_str,
        re.IGNORECASE,
    )
    if m_trimester:
        mon_token = m_trimester.group(1).lower()[:3]
        term_year = int(m_trimester.group(2))
        term_month = {
            "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
            "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
        }.get(mon_token)
        if term_month:
            candidates = []
            for rec in schedule.get("records") or []:
                label = str((rec or {}).get("date_label") or "")
                if not label:
                    continue
                for _, _, dt, _ in extract_dates(f"{label} {term_year}"):
                    if dt.year == term_year and dt.month == term_month and 1 <= dt.day <= 14:
                        candidates.append(dt)
            if candidates:
                return _monday_of(min(candidates))
    return None


def infer_week1_monday(discussions, *, config=None, clic_data=None):
    """Determine Week 1 Monday from config override, majority vote of (Week N, Date) pairs, or CLiC term data."""
    cfg = load_calendar_config() if config is None else (config or {})
    for cfg_key in ("week1_monday", "term_start_date"):
        if isinstance(cfg.get(cfg_key), str):
            try:
                d = date.fromisoformat(cfg[cfg_key].strip())
                return _monday_of(d)
            except ValueError:
                pass
    if isinstance(cfg.get("teaching_end_date"), str):
        try:
            end_d = date.fromisoformat(cfg["teaching_end_date"].strip())
            return _monday_of(end_d - timedelta(days=14 * 7 - 1))
        except ValueError:
            pass

    votes = Counter()
    for disc in discussions or []:
        created_ts = _valid_announcement_timestamp(disc.get("created_at"))
        modified_ts = _valid_announcement_timestamp(disc.get("modified_at"))
        ts = created_ts if created_ts is not None else (modified_ts or 0)
        ref_date = datetime.fromtimestamp(ts, tz=MYT).date() if ts else None
        title = disc.get("title") or ""
        body = clean_announcement_body(disc.get("body_markdown") or "", title=title)
        full = f"{title}\n{body}"

        # Check line-by-line (Week N + Date on the same line)
        for line in full.splitlines():
            w_matches = list(_WEEK_NUM_RE.finditer(line))
            d_matches = extract_dates(line, ref_date=ref_date)
            if len(w_matches) == 1 and d_matches:
                w = int(w_matches[0].group("w"))
                if 1 <= w <= 16:
                    # Pick the closest date to the Week N token
                    w_pos = w_matches[0].start()
                    _, _, dt, has_year = min(d_matches, key=lambda x: abs(x[0] - w_pos))
                    wk1 = _monday_of(dt) - timedelta(days=(w - 1) * 7)
                    votes[wk1] += 2 if has_year else 1

        # Also check title "Week N ..." paired with first line date (e.g. "Week 1 Teaching Calendar" + "9 November - 13 November 2026")
        tw = list(_WEEK_NUM_RE.finditer(title))
        if len(tw) == 1:
            w = int(tw[0].group("w"))
            if 1 <= w <= 16:
                first_dates = extract_dates("\n".join(body.splitlines()[:6]), ref_date=ref_date)
                if first_dates:
                    _, _, dt, has_year = first_dates[0]
                    wk1 = _monday_of(dt) - timedelta(days=(w - 1) * 7)
                    votes[wk1] += 2 if has_year else 1

    if votes:
        best, _ = votes.most_common(1)[0]
        return best
    return _infer_week1_from_clic(clic_data, cfg)


def week_monday(week1_monday, week_num, *, config=None):
    """Map academic week number (1-based) to its Monday date, honoring optional break config."""
    if week1_monday is None or not (1 <= week_num <= 20):
        return None
    cfg = load_calendar_config() if config is None else (config or {})
    break_after = cfg.get("midterm_break_after_week")
    break_weeks = int(cfg.get("midterm_break_weeks") or 0)
    offset_weeks = week_num - 1
    if isinstance(break_after, int) and break_weeks > 0 and week_num > break_after:
        offset_weeks += break_weeks
    return week1_monday + timedelta(days=offset_weeks * 7)


def _slug(text):
    cleaned = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return cleaned[:32] or "notice"


def _extract_label_from_line(line, fallback_title):
    s = line.strip(" -*•\t")
    # Cut before " on <date>" or " at <time>" to keep event summary short & clean
    cut = re.split(r"\s+\bon\s+\d{1,2}(?:st|nd|rd|th)?\s+|\s+\bon\s+(?:mon|tue|wed|thu|fri|sat|sun)", s, maxsplit=1, flags=re.IGNORECASE)[0].strip(" :,-")
    if 3 <= len(cut) <= 72 and _ASSESSMENT_RE.search(cut):
        return cut
    return fallback_title.strip()[:72]


_WEEK_EXPLICIT_RE = re.compile(r"(?:week\s*[:\-]\s*week\s*|in\s+week\s+|during\s+week\s+|on\s+week\s+)(\d{1,2})\b", re.IGNORECASE)
_WEEK_BARE_RE = re.compile(r"\bweek\s+(\d{1,2})\b", re.IGNORECASE)
_WEEK_STANDALONE_RE = re.compile(r"\s*(?:week\s*[:\-]\s*(?:week\s+)?\d{1,2}|week\s+\d{1,2})\s*[.:]?\s*", re.IGNORECASE)
# Activities that get their own Week N in announcements but are not the assessment itself.
_OTHER_WEEK_ACTIVITY_RE = re.compile(
    r"\b(?:blended|tutorials?|replacement|lectures?|class(?:es)?|online|consultation|break|holidays?)\b", re.IGNORECASE)
# The subset that is never just the venue of an assessment ("Quiz 1 in tutorial class in Week 6" is fine,
# "Midterm blended learning Week 11" is not): a clause naming both is too ambiguous to date.
_OWN_WEEK_ACTIVITY_RE = re.compile(r"\b(?:blended|replacement|consultation|break|holidays?)\b", re.IGNORECASE)
# Curriculum coverage ("covers Week 1 to Week 5 lectures") names taught weeks, not when the assessment is held.
_WEEK_COVERAGE_RE = re.compile(r"\b(?:cover(?:s|ed|ing|age)?|syllabus|based\s+on)\b.*$", re.IGNORECASE)
_WEEK_RANGE_RE = re.compile(
    r"\b(?:from\s+)?weeks?\s*\d{1,2}\s*(?:-|–|—|to|until|till|through|thru)\s*(?:weeks?\s*)?\d{1,2}\b",
    re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n")
_CLAUSE_SPLIT_RE = re.compile(
    r"[,;]|\s+(?:and|or|while|but|whereas|plus|then|also|meanwhile|however|whilst)\s+|\s+[-–—]\s+", re.IGNORECASE)
_RELATIVE_TOMORROW_RE = re.compile(r"\btomorrow\b", re.IGNORECASE)
_RELATIVE_OTHER_RE = re.compile(
    r"\b(?:today|tonight|yesterday|day\s+after|next\s+\w+|this\s+(?:week|coming|mon|tue|wed|thu|fri|sat|sun)\w*|"
    r"coming\s+\w+day|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b",
    re.IGNORECASE,
)


def _assessment_week_number(title, body):
    """Week number the text ties to the assessment itself, or None.

    Each Week N is judged inside its own clause (split at sentence ends, commas, semicolons, dashes and
    conjunctions). A clause naming an assessment counts unless it also names blended learning, a replacement
    class, a break or consultation. A clause without an assessment counts only when neither it nor its
    sentence mentions another activity, so "Midterm tomorrow; blended learning is in Week 11" gives None.
    A title naming blended learning, a replacement, a break or consultation also blocks such a clause, while a
    venue word ("Online Quiz 1", "Quiz 1 - Tutorial Class") does not.
    Explicit "in/during/on week N" phrasing wins over a bare "Week N"."""
    explicit, bare = [], []
    title_has_other_activity = bool(_OWN_WEEK_ACTIVITY_RE.search(title or ""))
    for sentence in [title or ""] + _SENTENCE_SPLIT_RE.split(body or ""):
        if not _WEEK_BARE_RE.search(sentence):
            continue
        sentence_other = bool(_OTHER_WEEK_ACTIVITY_RE.search(sentence))
        for clause in _CLAUSE_SPLIT_RE.split(sentence):
            if clause:
                clause = _WEEK_RANGE_RE.sub(" ", _WEEK_COVERAGE_RE.sub("", clause))
            if not clause or not _WEEK_BARE_RE.search(clause):
                continue
            if _ASSESSMENT_RE.search(clause):
                if _OWN_WEEK_ACTIVITY_RE.search(clause):
                    continue
            elif (sentence_other or title_has_other_activity
                  or not _WEEK_STANDALONE_RE.fullmatch(clause.strip(" -*•\t"))):
                continue
            explicit.extend(int(m.group(1)) for m in _WEEK_EXPLICIT_RE.finditer(clause))
            bare.extend(int(m.group(1)) for m in _WEEK_BARE_RE.finditer(clause))
    weeks = explicit or bare
    return weeks[0] if weeks else None


def _reliable_created_date(disc):
    """Asia/Kuala_Lumpur posting date from the original created_at, or None when it is missing or invalid.

    modified_at and the runtime date are never used: an edit does not move what "tomorrow" meant."""
    created = _valid_announcement_timestamp(disc.get("created_at"))
    return datetime.fromtimestamp(created, tz=MYT).date() if created is not None else None


def _valid_announcement_timestamp(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
        return None
    try:
        datetime.fromtimestamp(value, tz=MYT)
    except (OverflowError, OSError, ValueError):
        return None
    return value


def _relative_label(line, relative_match):
    head = line[:relative_match.start()].strip(" -*•\t:,")
    head = re.sub(r"\s+(?:is|are|will\s+be(?:\s+held)?|on|by|at)$", "", head, flags=re.IGNORECASE)
    head = re.sub(r"^(?:the|a|an|reminder\s*[:\-]?)\s+", "", head, flags=re.IGNORECASE).strip()
    return head[:1].upper() + head[1:] if head else head


def _assessment_identity(notice):
    return (notice.get("course_id"),
            canonical_assessment(notice.get("title")) or canonical_assessment(notice.get("source_title")),
            notice.get("start_epoch"), notice.get("end_epoch"))


def _drop_relative_duplicates(notices):
    """A relative-dated assessment ("tomorrow") that matches an absolutely dated one exactly is the same
    exam: keep only the absolute announcement's event so its identity stays unchanged."""
    absolute = {_assessment_identity(n) for n in notices if n.get("category") == "assessment" and not n.get("relative_date")}
    return [n for n in notices if not (n.get("relative_date") and _assessment_identity(n)[1] and _assessment_identity(n) in absolute)]


def extract_announcement_notices(discussions, *, week1_monday=None, config=None, sections=None, clic_data=None):
    """Extract structured calendar-worthy notices (assessments, blended weeks, class changes) from discussions."""
    cfg = load_calendar_config() if config is None else config
    wk1 = week1_monday if week1_monday is not None else infer_week1_monday(discussions, config=cfg)
    estimated = False
    if wk1 is None and clic_data:
        wk1 = _infer_week1_from_clic(clic_data, cfg)
        schedule = clic_data.get("class_schedule") or {}
        term = str(schedule.get("term") or (clic_data.get("attendance") or {}).get("term") or "")
        code = re.search(r"\b(\d{4})\b", term)
        mapped = code and code.group(1) in (cfg.get("term_week1_map") or {})
        estimated = bool(wk1 and not mapped and not any(
            schedule.get(k) or clic_data.get(k) for k in ("week1_monday", "term_start_date")))
    sections_map = load_section_profile() if sections is None else (sections or {})
    notices = []
    undated = []
    unparsed_high_signal = []
    seen = set()

    _HIGH_SIGNAL_RE = re.compile(
        r"\b(replacement|online|reschedul|postpon|cancel|exam|mid[-\s]?term|quiz|test|"
        r"assignment|project|deadline|due\s+(?:date|by|on)|submission|viva|presentation)\b",
        re.IGNORECASE,
    )

    for disc in discussions or []:
        before_count = len(notices)
        before_undated = len(undated)
        disc_id = disc.get("discussion_id")
        course_id = disc.get("course_id")
        course_name = disc.get("course_name") or f"Course {course_id}"
        forum_name = disc.get("forum_name") or "Announcements"
        title = (disc.get("title") or "").strip()
        source_url = disc.get("source_url") or ""
        created_ts = _valid_announcement_timestamp(disc.get("created_at"))
        modified_ts = _valid_announcement_timestamp(disc.get("modified_at"))
        ts = created_ts if created_ts is not None else (modified_ts or 0)
        ref_date = datetime.fromtimestamp(ts, tz=MYT).date() if ts else None
        raw_markdown = disc.get("body_markdown") or ""
        if not matches_section(forum_name, course_name, sections_map):
            continue
        if not matches_section(title, course_name, sections_map):
            continue
        body = clean_announcement_body(raw_markdown, title=title)
        full_text = f"{title}\n{body}"

        def _add(notice):
            dedup_key = (notice["discussion_id"], notice["category"], notice["event_date"], notice["slug"])
            if dedup_key in seen:
                return
            seen.add(dedup_key)
            notices.append(notice)

        # 1. Blended learning weeks (e.g., "blended learning weeks ... are week 5, week 7 and week 11")
        if _BLENDED_RE.search(full_text) and wk1 is not None:
            weeks_found = []
            for m in _WEEK_LIST_RE.finditer(full_text):
                for num in re.findall(r"\d{1,2}", m.group("nums")):
                    w = int(num)
                    if 1 <= w <= 16 and w not in weeks_found:
                        weeks_found.append(w)
            for w in weeks_found:
                mon = week_monday(wk1, w, config=config)
                if mon is None:
                    continue
                fri = mon + timedelta(days=4)
                start_dt = datetime(mon.year, mon.month, mon.day, 8, 30, tzinfo=MYT)
                end_dt = datetime(mon.year, mon.month, mon.day, 9, 0, tzinfo=MYT)
                _add({
                    "discussion_id": disc_id,
                    "course_id": course_id,
                    "course_name": course_name,
                    "forum_name": forum_name,
                    "category": "blended_week",
                    "slug": f"blended-w{w}",
                    "title": f"Blended Learning Week {w} ({mon.strftime('%m/%d')}–{fri.strftime('%m/%d')})",
                    "event_date": mon.isoformat(),
                    "start_epoch": int(start_dt.timestamp()),
                    "end_epoch": int(end_dt.timestamp()),
                    "week_num": w,
                    "reminder_days": [1],
                    "excerpt": body[:450],
                    "source_url": source_url,
                    "source_title": title,
                    "confidence": "high",
                    "timing": "week",
                    "posted_at": ts,
                })

        # 2. Explicit-date assessments (Quiz / Test / Midterm / Exam / Lab exercise / Viva / Presentation)
        explicit_assessment_found = False
        ambiguous_date = False
        relative_review = False
        created_day = _reliable_created_date(disc)
        section_heading = ""
        lines = body.splitlines()
        for idx, line in enumerate(lines):
            s = line.strip()
            if not s or _NOISE_LINE_RE.search(s):
                continue
            if _ALL_SECTIONS_RE.search(s):
                section_heading = ""
            elif re.fullmatch(r"\s*[-*#]*\s*(?:TC|TT|TL|TM)\d+[A-Z]?\s*[:\-]?\s*", s, re.I):
                section_heading = s
                continue
            dates_on_line = extract_dates(s, ref_date=ref_date)
            relative = _RELATIVE_TOMORROW_RE.search(s)
            if relative and dates_on_line:
                # "tomorrow, 2.10pm" must not read the time "2.10" as 2 October.
                times = [(m.start(), m.end()) for rx in (_TIME_RANGE_RE, _TIME_SINGLE_RE) for m in rx.finditer(s)]
                dates_on_line = [d for d in dates_on_line if not any(d[0] < end and d[1] > start for start, end in times)]
            if dates_on_line:
                relative = None
            elif not relative:
                continue
            has_assessment = bool(_ASSESSMENT_RE.search(s)) or (bool(_ASSESSMENT_RE.search(title)) and re.search(r"\b(date|on|time)\b", s, re.IGNORECASE))
            if not has_assessment or _RESULT_LINE_RE.search(s) or _ADMIN_REQUEST_LINE_RE.search(s):
                continue
            if not matches_section(s, course_name, sections_map):
                continue
            if section_heading and not _SECTION_TOKEN_RE.search(s) and not matches_section(section_heading, course_name, sections_map):
                continue
            if relative:
                # "tomorrow" is resolved only against the original posting date; anything less certain goes to review.
                if (created_day is None or len(_RELATIVE_TOMORROW_RE.findall(s)) != 1 or _RELATIVE_OTHER_RE.search(s)
                        or not _ASSESSMENT_RE.search(s[:relative.start()])):
                    relative_review = True
                    continue
                dates_on_line = [(relative.start(), relative.end(), created_day + timedelta(days=1), True)]
            moved = _RESCHEDULE_TO_RE.search(s)
            if re.search(r"\b(?:postponed|rescheduled|moved|shifted|changed)\b", s, re.I) and len(dates_on_line) > 1:
                marker = list(re.finditer(r"\b(?:to|until|new\s+date\s*:)\s*", s, re.I))
                if not marker:
                    ambiguous_date = True
                    continue
                after = [d for d in dates_on_line if d[0] >= marker[-1].end() - 1]
                if not after:
                    ambiguous_date = True
                    continue
                dates_on_line = after
                moved = None
            if moved:
                after = [d for d in dates_on_line if d[0] >= moved.end() - 1]
                if after:
                    dates_on_line = after
            _, _, ev_date, _ = dates_on_line[0]
            detail_lines = [s]
            time_line = None
            for nxt_raw in lines[idx + 1:]:
                nxt = nxt_raw.strip()
                if not nxt:
                    continue
                if extract_dates(nxt, ref_date=ref_date):
                    break
                if _DETAIL_FIELD_RE.match(nxt):
                    detail_lines.append(nxt)
                    if time_line is None and _TIME_FIELD_RE.match(nxt):
                        time_line = nxt
                    continue
                break
            label = _extract_label_from_line(_relative_label(s, relative) if relative else s, title)
            default_dur = 120 if _MAJOR_ASSESSMENT_RE.search(label) else 60
            span = extract_time_span(s, default_duration_minutes=default_dur)
            if not span and time_line:
                span = extract_time_span(time_line, default_duration_minutes=default_dur)
            if span is None and re.match(r"^\s*date\s*[:\-]", s, re.IGNORECASE):
                for look_i in range(idx + 1, len(lines)):
                    nxt = lines[look_i].strip()
                    if not nxt:
                        continue
                    if re.match(r"^\s*time\s*[:\-]", nxt, re.IGNORECASE):
                        span = extract_time_span(nxt, default_duration_minutes=default_dur)
                    break
            if span:
                (sh, sm), (eh, em) = span
                start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, sh, sm, tzinfo=MYT)
                end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, eh, em, tzinfo=MYT)
            else:
                # Date known, time not announced: an 08:00 marker in Google Calendar, all-day in .ics.
                start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, 8, 0, tzinfo=MYT)
                end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, 8, 30, tzinfo=MYT)
            is_major = bool(_MAJOR_ASSESSMENT_RE.search(label)) or bool(re.search(r"\b([3-9]\d|100)\s*%", label))
            _add({
                "discussion_id": disc_id,
                "course_id": course_id,
                "course_name": course_name,
                "forum_name": forum_name,
                "category": "assessment",
                "slug": _slug(label),
                "title": label,
                "event_date": ev_date.isoformat(),
                "start_epoch": int(start_dt.timestamp()),
                "end_epoch": int(end_dt.timestamp()),
                "week_num": None,
                "reminder_days": [14, 7, 3, 1] if is_major else [7, 3, 1],
                "excerpt": " | ".join(detail_lines)[:350],
                "source_url": source_url,
                "source_title": title,
                "confidence": "high",
                "timing": "timed" if span else "date_only",
                "posted_at": ts,
                **({"relative_date": "tomorrow"} if relative else {}),
            })
            explicit_assessment_found = True

        week_assessment_found = False
        # 3. Week-only assessments (e.g., "Quiz 1: Week 6 - Tutorial Class" or body "Week: Week 4")
        if not explicit_assessment_found and _ASSESSMENT_RE.search(title) and wk1 is not None:
            week_num = _assessment_week_number(title, body)
            if week_num is not None:
                w = week_num
                mon = week_monday(wk1, w, config=config)
                if mon is not None:
                    fri = mon + timedelta(days=4)
                    start_dt = datetime(mon.year, mon.month, mon.day, 8, 30, tzinfo=MYT)
                    end_dt = datetime(mon.year, mon.month, mon.day, 9, 0, tzinfo=MYT)
                    is_major = bool(_MAJOR_ASSESSMENT_RE.search(title))
                    _add({
                        "discussion_id": disc_id,
                        "course_id": course_id,
                        "course_name": course_name,
                        "forum_name": forum_name,
                        "category": "assessment_week",
                        "slug": f"{_slug(title)}-w{w}",
                        "title": f"{title} (Week {w}, {mon.strftime('%m/%d')}–{fri.strftime('%m/%d')})",
                        "event_date": mon.isoformat(),
                        "start_epoch": int(start_dt.timestamp()),
                        "end_epoch": int(end_dt.timestamp()),
                        "week_num": w,
                        "reminder_days": [14, 7, 3, 1] if is_major else [7, 3, 1],
                        "excerpt": body[:450],
                        "source_url": source_url,
                        "source_title": title,
                        "confidence": "medium",
                        "timing": "week",
                        "posted_at": ts,
                    })
                    week_assessment_found = True

        if ambiguous_date:
            undated.append({"course_id": course_id, "course_name": course_name, "title": title[:120],
                            "source_url": source_url, "source": "announcement", "reason": "ambiguous_reschedule"})
        elif relative_review and not explicit_assessment_found and not week_assessment_found:
            undated.append({"course_id": course_id, "course_name": course_name, "title": title[:120],
                            "source_url": source_url, "source": "announcement", "reason": "relative_date_unverified"})
        elif (not explicit_assessment_found and not week_assessment_found and _ASSESSMENT_RE.search(title)
                and not _RESULT_LINE_RE.search(title)):
            has_week_ref = bool(re.search(r"\bweek\s*\d", full_text, re.IGNORECASE))
            undated.append({"course_id": course_id, "course_name": course_name, "title": title[:120],
                            "source_url": source_url, "source": "announcement",
                            "reason": "week1_unknown" if wk1 is None and has_week_ref else "no_date_or_week"})

        # 4. Replacement / Online / Rescheduled class with explicit date
        if not explicit_assessment_found and _CLASS_CHANGE_RE.search(title):
            date_m = re.search(r"date\s*[:\-]\s*(.+)", body, re.IGNORECASE)
            time_m = re.search(r"time\s*[:\-]\s*(.+)", body, re.IGNORECASE)
            target_text = date_m.group(1) if date_m else f"{title}\n{body}"
            dates_found = extract_dates(target_text, ref_date=ref_date)
            if dates_found:
                _, _, ev_date, _ = dates_found[0]
                time_src = time_m.group(1) if time_m else target_text
                span = extract_time_span(time_src, default_duration_minutes=120)
                if span:
                    (sh, sm), (eh, em) = span
                    start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, sh, sm, tzinfo=MYT)
                    end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, eh, em, tzinfo=MYT)
                else:
                    start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, 8, 0, tzinfo=MYT)
                    end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, 8, 30, tzinfo=MYT)
                meeting_url = extract_meeting_url(raw_markdown)
                notice = {
                    "discussion_id": disc_id,
                    "course_id": course_id,
                    "course_name": course_name,
                    "forum_name": forum_name,
                    "category": "class_change",
                    "slug": _slug(title),
                    "title": title[:72],
                    "event_date": ev_date.isoformat(),
                    "start_epoch": int(start_dt.timestamp()),
                    "end_epoch": int(end_dt.timestamp()),
                    "week_num": None,
                    "reminder_days": [1],
                    "excerpt": body[:400],
                    "source_url": source_url,
                    "source_title": title,
                    "confidence": "medium",
                    "timing": "timed" if span else "date_only",
                    "posted_at": ts,
                }
                if meeting_url:
                    notice["meeting_url"] = meeting_url
                _add(notice)

        # 5. Multi-section weekly schedule / online-or-replacement bullet items (e.g., "Week 5 Teaching Calendar")
        branch5_emitted = False
        if not explicit_assessment_found and not _CLASS_CHANGE_RE.search(title):
            body_has_online = bool(re.search(r"\b(online|replacement|teams\.microsoft\.com)\b", raw_markdown, re.IGNORECASE))
            if body_has_online:
                lines = [
                    ln.strip()
                    for ln in raw_markdown.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ").splitlines()
                ]
                cur_date = None
                cur_heading = ""
                pending_label = ""
                idx = 0
                while idx < len(lines):
                    s_raw = lines[idx]
                    idx += 1
                    if not s_raw or _POST_HEADER_RE.match(s_raw):
                        continue
                    s_clean = _MD_LINK_RE.sub(lambda m: m.group(1), s_raw).strip(" -*•\t")
                    if not s_clean or _NOISE_LINE_RE.search(s_clean):
                        continue
                    line_dates = extract_dates(s_clean, ref_date=ref_date)
                    line_span = extract_time_span(s_clean, default_duration_minutes=120)
                    line_url = extract_meeting_url(s_raw)
                    if not line_dates and not line_span:
                        if _CLASS_CHANGE_RE.search(s_clean) and len(s_clean) <= 80:
                            pending_label = s_clean
                        continue
                    if line_dates and not line_span:
                        cur_date = line_dates[0][2]
                        cur_heading = s_clean
                        if not _CLASS_CHANGE_RE.search(s_clean):
                            pending_label = ""
                        continue
                    ev_date = line_dates[0][2] if line_dates else cur_date
                    if ev_date is None or not line_span:
                        continue
                    # Look ahead through short metadata lines (Section:, Teams link) before next date/time block
                    meta_lines = []
                    meta_url = line_url
                    j = idx
                    while j < len(lines) and len(meta_lines) < 4:
                        nxt_raw = lines[j]
                        if not nxt_raw:
                            j += 1
                            continue
                        nxt_clean = _MD_LINK_RE.sub(lambda m: m.group(1), nxt_raw).strip(" -*•\t")
                        if not nxt_clean:
                            j += 1
                            continue
                        if extract_dates(nxt_clean, ref_date=ref_date) or extract_time_span(nxt_clean, default_duration_minutes=120):
                            break
                        if _CLASS_CHANGE_RE.search(nxt_clean) and not extract_meeting_url(nxt_raw) and not re.search(r"\bsection\s*:", nxt_clean, re.IGNORECASE):
                            break
                        meta_lines.append(nxt_clean)
                        if not meta_url:
                            meta_url = extract_meeting_url(nxt_raw)
                        j += 1
                    meta_text = " | ".join(meta_lines)
                    is_online_or_rep = bool(
                        meta_url
                        or re.search(r"\b(online|replacement)\b", s_clean, re.IGNORECASE)
                        or re.search(r"\b(online|replacement)\b", cur_heading, re.IGNORECASE)
                        or pending_label
                    )
                    if not is_online_or_rep:
                        continue
                    sec_check_text = f"{s_clean} {meta_text}" if pending_label else s_clean
                    if not matches_section(sec_check_text, course_name, sections_map):
                        pending_label = ""
                        continue
                    if not pending_label and not matches_section(cur_heading, course_name, sections_map):
                        continue
                    (sh, sm), (eh, em) = line_span
                    start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, sh, sm, tzinfo=MYT)
                    end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, eh, em, tzinfo=MYT)
                    sec_tokens = [m.group(0).upper() for m in _SECTION_TOKEN_RE.finditer(sec_check_text)]
                    sec_prefix = " ".join(dict.fromkeys(sec_tokens))
                    if pending_label:
                        heading_tail = pending_label
                    else:
                        heading_tail = cur_heading.split("—", 1)[-1].split("-", 1)[-1].strip() if cur_heading else title
                    item_title = f"{sec_prefix} {heading_tail}".strip() if sec_prefix else heading_tail
                    item_title = item_title[:72] or title[:72]
                    excerpt = f"{s_clean} | {meta_text}".strip(" |")[:350] if meta_text else s_clean[:350]
                    notice = {
                        "discussion_id": disc_id,
                        "course_id": course_id,
                        "course_name": course_name,
                        "forum_name": forum_name,
                        "category": "class_change",
                        "slug": _slug(f"{sec_prefix}-{heading_tail}") if sec_prefix else _slug(item_title),
                        "title": item_title,
                        "event_date": ev_date.isoformat(),
                        "start_epoch": int(start_dt.timestamp()),
                        "end_epoch": int(end_dt.timestamp()),
                        "week_num": None,
                        "reminder_days": [1],
                        "excerpt": excerpt,
                        "source_url": source_url,
                        "source_title": title,
                        "confidence": "high" if meta_url else "medium",
                        "timing": "timed",
                        "posted_at": ts,
                    }
                    if meta_url:
                        notice["meeting_url"] = meta_url
                    _add(notice)
                    branch5_emitted = True
                    pending_label = ""
                    idx = j

        # 6. Fallback for short single-date class-change notices where keywords only appear in the body (e.g., "Week 7 - TT1L")
        if (
            not explicit_assessment_found
            and not _CLASS_CHANGE_RE.search(title)
            and not branch5_emitted
            and _CLASS_CHANGE_RE.search(body)
            and not _NOISE_LINE_RE.search(body)
            and matches_section(title, course_name, sections_map)
        ):
            body_dates = extract_dates(body, ref_date=ref_date)
            unique_dates = list(dict.fromkeys(d[2] for d in body_dates))
            if len(unique_dates) == 1:
                ev_date = unique_dates[0]
                span = extract_time_span(body, default_duration_minutes=120)
                if span:
                    (sh, sm), (eh, em) = span
                    start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, sh, sm, tzinfo=MYT)
                    end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, eh, em, tzinfo=MYT)
                else:
                    start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, 8, 0, tzinfo=MYT)
                    end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, 8, 30, tzinfo=MYT)
                meeting_url = extract_meeting_url(raw_markdown)
                notice = {
                    "discussion_id": disc_id,
                    "course_id": course_id,
                    "course_name": course_name,
                    "forum_name": forum_name,
                    "category": "class_change",
                    "slug": _slug(f"{title}-online") if re.search(r"\bonline\b", body, re.IGNORECASE) else _slug(title),
                    "title": title[:72],
                    "event_date": ev_date.isoformat(),
                    "start_epoch": int(start_dt.timestamp()),
                    "end_epoch": int(end_dt.timestamp()),
                    "week_num": None,
                    "reminder_days": [1],
                    "excerpt": body[:400],
                    "source_url": source_url,
                    "source_title": title,
                    "confidence": "medium",
                    "timing": "timed" if span else "date_only",
                    "posted_at": ts,
                }
                if meeting_url:
                    notice["meeting_url"] = meeting_url
                _add(notice)

        # Surface high-signal dated notices that produced zero calendar items instead of dropping them silently.
        if (
            len(notices) == before_count
            and len(undated) == before_undated
            and not _RESULT_LINE_RE.search(title)
            and not _NOISE_LINE_RE.search(full_text)
            and _HIGH_SIGNAL_RE.search(full_text)
            and extract_dates(full_text, ref_date=ref_date)
        ):
            unparsed_high_signal.append({
                "discussion_id": disc_id,
                "course_id": course_id,
                "course_name": course_name,
                "title": title[:120],
                "source_url": source_url,
                "reason": "high_signal_unparsed",
            })

    notices = resolve_corrections(_drop_relative_duplicates(notices))
    if estimated:
        for notice in notices:
            if notice.get("week_num"):
                notice["review_required"] = True
                notice["week_anchor"] = "estimated_from_timetable"
    notices.sort(key=lambda n: (n["start_epoch"], n["discussion_id"] or 0, n["slug"]))
    return {
        "week1_monday": wk1.isoformat() if wk1 else None,
        "week1_estimated": estimated,
        "notices": notices,
        "undated": undated,
        "unparsed_high_signal": unparsed_high_signal,
    }
