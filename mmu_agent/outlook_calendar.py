"""Extract calendar-worthy academic notices (exams, deadlines, class changes) from Outlook Web cache."""
import hashlib
import re
import time
from datetime import datetime
from email.utils import parsedate_to_datetime

from .announcement_parser import (
    MYT,
    _ASSESSMENT_RE,
    _CLASS_CHANGE_RE,
    _MAJOR_ASSESSMENT_RE,
    _NOISE_LINE_RE,
    _RESCHEDULE_TO_RE,
    _RESULT_LINE_RE,
    canonical_assessment,
    extract_dates,
    extract_meeting_url,
    extract_time_span,
)
from .ego_runtime import is_module_enabled
from .outlook_parser import OUTLOOK_HOME_URL, normalize_meeting_url
from .outlook_store import load_outlook_cache

_COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,5}\d{3,5}[A-Z]?)\b")
_SENDER_COURSE_CODE_RE = re.compile(r"(?<![A-Z])([A-Z]{2,5}\d{3,5}[A-Z]?)\b")
_EBWISE_NOTIFY_SENDER = "noreply@ebwise.mmu.edu.my"
_EBWISE_POST_HEADER_RE = re.compile(
    r"(?:\bForums?\s*[»>]\s*[^\n»>]+?\s*[»>]\s*[^\n]+?\s+)?\bby\s+[^\n—–\-]{2,80}?\s+[-–—]\s+"
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+\d{1,2}\s+[A-Za-z]+\s+20\d{2}"
    r"(?:,?\s+\d{1,2}:\d{2}\s*(?:AM|PM))?",
    re.IGNORECASE,
)
_TITLE_PREFIX_RE = re.compile(r"\b(?:prof(?:essor)?|assoc\.?\s*prof\.?|dr|ts|ir|mr|mrs|ms|miss|madam|encik|puan|cik)\.?\s+", re.IGNORECASE)
_CAMPUS_EVENT_NOISE_RE = re.compile(
    r"\b(club|society|carnival|webinar|workshop|career\s+fair|hackathon|competition|scholarship|"
    r"survey|blood\s+donation|bazaar|concert|festival|townhall|orientation|alumni|registration\s+open)\b",
    re.IGNORECASE,
)
_DEADLINE_RE = re.compile(
    r"\b(assignment(?:\s*#?\s*\d+)?|deadline|due\s+(?:date|by|on)|submission(?:\s+deadline)?|"
    r"project(?:\s*#?\s*\d+)?|report(?:\s+submission)?)\b",
    re.IGNORECASE,
)
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(text):
    return _SLUG_RE.sub("-", (text or "").lower()).strip("-")[:48] or "outlook-notice"


def _parse_received_at(value, *, fallback_epoch):
    """Best-effort parse of Outlook received_at text into (epoch, MYT date)."""
    fallback_dt = datetime.fromtimestamp(fallback_epoch, tz=MYT)
    if not isinstance(value, str) or not value.strip():
        return fallback_epoch, fallback_dt.date()
    raw = value.strip()
    try:
        iso = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=MYT)
        else:
            dt = dt.astimezone(MYT)
        return int(dt.timestamp()), dt.date()
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=MYT)
        else:
            dt = dt.astimezone(MYT)
        return int(dt.timestamp()), dt.date()
    except (TypeError, ValueError):
        pass
    dates = extract_dates(raw, ref_date=fallback_dt.date())
    if dates:
        day = dates[0][2]
        dt = datetime(day.year, day.month, day.day, 9, 0, tzinfo=MYT)
        return int(dt.timestamp()), day
    return fallback_epoch, fallback_dt.date()


def _normalize_person(name):
    cleaned = _TITLE_PREFIX_RE.sub(" ", str(name or "").strip().lower())
    cleaned = re.sub(r"[^a-z\s]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_course_title_phrase(course_name):
    """Strip leading course code like 'MESF6223-' to get a matchable course title phrase."""
    raw = str(course_name or "").strip()
    if "-" in raw:
        left, right = raw.split("-", 1)
        if _COURSE_CODE_RE.search(left.upper()):
            raw = right.strip()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", raw.lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    words = [w for w in cleaned.split() if len(w) >= 2]
    return cleaned if len(words) >= 2 and len(cleaned) >= 8 else ""


def _build_course_index(courses, discussions=None):
    code_map = {}
    title_map = []
    lecturer_map = {}
    for course in courses or []:
        if not isinstance(course, dict):
            continue
        name = str(course.get("name") or "").strip()
        cid = course.get("id")
        if not name or cid is None:
            continue
        for code in _COURSE_CODE_RE.findall(name.upper()):
            code_map.setdefault(code, (cid, name))
        phrase = _extract_course_title_phrase(name)
        if phrase:
            title_map.append((phrase, cid, name))
    for disc in discussions or []:
        if not isinstance(disc, dict):
            continue
        author = _normalize_person(disc.get("author"))
        cid = disc.get("course_id")
        cname = str(disc.get("course_name") or "").strip()
        if author and len(author.split()) >= 2 and cid is not None and cname:
            lecturer_map.setdefault(author, set()).add((cid, cname))
    return code_map, title_map, lecturer_map


def _match_course(text, sender_name, sender_email, course_index):
    """Smart 3-tier course link-up: course code -> course title -> known course lecturer / eBwise noreply."""
    code_map, title_map, lecturer_map = course_index
    text_upper = (text or "").upper()
    for code in _COURSE_CODE_RE.findall(text_upper):
        if code in code_map:
            return code_map[code], "course_code"

    text_norm = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())).strip()
    for phrase, cid, cname in title_map:
        if phrase in text_norm:
            return (cid, cname), "course_title"

    sender_low = (sender_email or "").strip().lower()
    if _EBWISE_NOTIFY_SENDER in sender_low:
        return ("outlook", "MMU eBwise (Outlook)"), "ebwise_noreply"

    if sender_low.endswith("@mmu.edu.my") or sender_low.endswith(".mmu.edu.my"):
        sender_local = sender_low.split("@", 1)[0].upper()
        for src in ((sender_name or "").upper(), sender_local):
            for code in _SENDER_COURSE_CODE_RE.findall(src):
                if code in code_map:
                    return code_map[code], "sender_course_code"
        person = _normalize_person(sender_name)
        if person and person in lecturer_map:
            matches = sorted(lecturer_map[person], key=lambda item: item[0])
            if len(matches) == 1:
                return matches[0], "lecturer_match"
            return ("outlook", "MMU Lecturer (Outlook)"), "lecturer_multi_course"
    return None, None


def _pick_event_date(text, *, ref_date):
    dates = extract_dates(text, ref_date=ref_date)
    if not dates:
        return None
    if len(dates) == 1:
        return dates[0][2]
    # When a reschedule sentence mentions an old date and a new date, prefer the target date after "to/until/on".
    resched = _RESCHEDULE_TO_RE.search(text)
    if resched:
        after = [d for d in dates if d[0] >= resched.end()]
        if after:
            return after[0][2]
    return dates[0][2]


def _outlook_canonical(text):
    canonical = canonical_assessment(text)
    if canonical:
        return canonical
    m = re.search(r"\b(assignment|project|report)\s*#?\s*(\d{1,2})?\b", text or "", re.IGNORECASE)
    if m:
        return m.group(1).lower() + (f"-{int(m.group(2))}" if m.group(2) else "")
    return None


def _extract_title(subject, combined, category):
    clean_subj = re.sub(r"^(?:(?:re|fw|fwd)\s*:\s*)+", "", (subject or "").strip(), flags=re.IGNORECASE).strip()
    if clean_subj and clean_subj != "(No subject)":
        return clean_subj[:72]
    pattern = _CLASS_CHANGE_RE if category == "class_change" else _ASSESSMENT_RE
    m = pattern.search(combined) or _DEADLINE_RE.search(combined)
    if m:
        return m.group(0).strip()[:72]
    return "Academic notice"


def extract_outlook_notices(messages, *, courses=None, discussions=None, now=None, return_review=False):
    """Extract deterministic dated notices from normalized Outlook Web messages.

    Matched emails (course code / course title / enrolled lecturer / eBwise noreply) become calendar notices.
    Unmatched @mmu.edu.my dated emails that look academic (not campus club/event blasts) are collected
    as review candidates so nothing important is silently dropped without polluting Google Calendar.
    """
    now_epoch = int(time.time()) if now is None else int(now)
    course_index = _build_course_index(courses, discussions=discussions)
    ebwise_titles = {
        str(d.get("title") or "").strip().lower()
        for d in (discussions or [])
        if isinstance(d, dict) and str(d.get("title") or "").strip()
    }
    notices = []
    review_candidates = []
    seen_keys = set()

    for msg in messages or []:
        if not isinstance(msg, dict) or not msg.get("is_academic"):
            continue
        subject = str(msg.get("subject") or "").strip()
        preview = str(msg.get("preview") or "").strip()
        sender_name = str(msg.get("sender_name") or "").strip()
        sender_email = str(msg.get("sender_email") or "").strip()
        # Skip truncated eBwise notification emails when the full forum discussion is already cached.
        if _EBWISE_NOTIFY_SENDER in sender_email.lower() and ebwise_titles:
            norm_subj = re.sub(r"^(?:(?:re|fw|fwd)\s*:\s*)+", "", subject, flags=re.IGNORECASE).strip()
            if ":" in norm_subj:
                norm_subj = norm_subj.split(":", 1)[1].strip()
            if norm_subj.lower() in ebwise_titles:
                continue
        combined = f"{subject}\n{preview}".strip()
        if not combined or _NOISE_LINE_RE.search(combined):
            continue
        if _RESULT_LINE_RE.search(subject) or (_RESULT_LINE_RE.search(combined) and not _CLASS_CHANGE_RE.search(combined)):
            continue

        is_assessment = bool(_ASSESSMENT_RE.search(combined) or _DEADLINE_RE.search(combined))
        is_class_change = bool(_CLASS_CHANGE_RE.search(combined))
        if not is_assessment and not is_class_change:
            continue

        posted_at, ref_date = _parse_received_at(msg.get("received_at"), fallback_epoch=now_epoch)
        # Strip Moodle forum post metadata header so "by <author> - Monday, 21 December 2026, 10:42 AM"
        # is never mistaken for the actual event date or time.
        parse_preview = _EBWISE_POST_HEADER_RE.sub(" ", preview).strip()
        parse_text = f"{subject}\n{parse_preview}".strip()
        ev_date = _pick_event_date(parse_text, ref_date=ref_date)
        if ev_date is None:
            continue

        matched, match_reason = _match_course(combined, sender_name, sender_email, course_index)
        category = "assessment" if is_assessment else "class_change"
        if matched is None:
            sender_low = sender_email.lower()
            has_other_course_code = bool(_COURSE_CODE_RE.search(combined.upper()))
            if (
                (sender_low.endswith("@mmu.edu.my") or sender_low.endswith(".mmu.edu.my"))
                and not has_other_course_code
                and not _CAMPUS_EVENT_NOISE_RE.search(combined)
            ):
                review_candidates.append({
                    "message_id": msg.get("message_id"),
                    "subject": subject or "(No subject)",
                    "sender_name": sender_name,
                    "sender_email": sender_email,
                    "category": category,
                    "event_date": ev_date.isoformat(),
                    "preview": preview[:240],
                    "source_url": msg.get("web_link") or OUTLOOK_HOME_URL,
                    "reason": "unmatched_mmu_academic_email",
                })
            continue
        course_id, course_name = matched
        title = _extract_title(subject, combined, category)
        is_major = bool(_MAJOR_ASSESSMENT_RE.search(combined))
        default_dur = 120 if (category == "class_change" or is_major) else 60
        span = extract_time_span(parse_text, default_duration_minutes=default_dur)
        if span:
            (sh, sm), (eh, em) = span
            start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, sh, sm, tzinfo=MYT)
            end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, eh, em, tzinfo=MYT)
            timing = "timed"
        else:
            start_dt = datetime(ev_date.year, ev_date.month, ev_date.day, 8, 0, tzinfo=MYT)
            end_dt = datetime(ev_date.year, ev_date.month, ev_date.day, 8, 30, tzinfo=MYT)
            timing = "date_only"

        canonical = _outlook_canonical(combined) if category == "assessment" else None
        msg_id = str(msg.get("message_id") or f"{sender_email}|{subject}|{ev_date.isoformat()}")
        msg_hash = hashlib.sha256(msg_id.encode("utf-8")).hexdigest()[:12]
        slug = canonical or _slug(title)
        date_compact = ev_date.isoformat().replace("-", "")

        if course_id != "outlook" and canonical:
            stable_key = f"{course_id}:{canonical}"
        else:
            stable_key = f"outlook:{msg_hash}:{slug}:{date_compact}"

        if stable_key in seen_keys:
            continue
        seen_keys.add(stable_key)

        reminder_days = ([14, 7, 3, 1] if is_major else [7, 3, 1]) if category == "assessment" else [1]
        # Prefer the validated reading-pane anchor URL; fall back to a URL visible in the list preview.
        meeting_url = normalize_meeting_url(msg.get("meeting_url")) or normalize_meeting_url(extract_meeting_url(combined))
        notice = {
            "discussion_id": None,
            "course_id": course_id,
            "course_name": course_name,
            "forum_name": "Outlook",
            "source": "outlook",
            "source_title": subject or title,
            "source_url": msg.get("web_link") or OUTLOOK_HOME_URL,
            "category": category,
            "slug": slug,
            "title": title,
            "event_date": ev_date.isoformat(),
            "start_epoch": int(start_dt.timestamp()),
            "end_epoch": int(end_dt.timestamp()),
            "week_num": None,
            "reminder_days": reminder_days,
            "excerpt": preview[:350],
            "confidence": "medium",
            "timing": timing,
            "posted_at": posted_at,
            "stable_key": stable_key,
            "match_reason": match_reason,
            "message_id": msg.get("message_id"),
        }
        if meeting_url:
            notice["meeting_url"] = meeting_url
        notices.append(notice)

    notices.sort(key=lambda n: (n["start_epoch"], n.get("stable_key", "")))
    if return_review:
        return notices, review_candidates
    return notices


def load_outlook_notices(pin, *, snapshot=None, deep=None, now=None, return_review=False):
    """Load dated academic notices from the local DPAPI-encrypted Outlook cache, if enabled and present."""
    if not is_module_enabled("outlook"):
        return ([], []) if return_review else []
    now_epoch = int(time.time()) if now is None else int(now)
    try:
        cached = load_outlook_cache(pin, now=now_epoch)
    except (FileNotFoundError, ValueError, OSError):
        return ([], []) if return_review else []
    courses = (snapshot or {}).get("courses", [])
    discussions = (deep or {}).get("discussions", [])
    return extract_outlook_notices(
        cached.get("messages") or [],
        courses=courses,
        discussions=discussions,
        now=now_epoch,
        return_review=return_review,
    )
