"""Read-only parsers for MMU CLIC (Oracle PeopleSoft Campus Solutions Fluid UI)."""
import re

CLIC_ORIGIN = "https://clic.mmu.edu.my"
CLIC_HOME_URL = f"{CLIC_ORIGIN}/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_LANDINGPAGE.GBL"
CLIC_URLS = {
    "class_schedule": (
        f"{CLIC_ORIGIN}/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_AGSTARTPAGE_NUI.GBL"
        "?CONTEXTIDPARAMS=TEMPLATE_ID%3aPTPPNAVCOL&scname=ADMN_CLASS_SCHEDULE"
        "&PTPPB_GROUPLET_ID=N_SSS_CLS_SCHDLE&CRefName=ADMN_NAVCOLL_10"
    ),
    "attendance": (
        f"{CLIC_ORIGIN}/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_AGSTARTPAGE_NUI.GBL"
        "?CONTEXTIDPARAMS=TEMPLATE_ID%3aPTPPNAVCOL&scname=ADMN_ATTENDANCE"
        "&PTPPB_GROUPLET_ID=N_SSS_ATTDNCE&CRefName=ADMN_NAVCOLL_7"
    ),
    "examinations": (
        f"{CLIC_ORIGIN}/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_AGSTARTPAGE_NUI.GBL"
        "?CONTEXTIDPARAMS=TEMPLATE_ID%3aPTPPNAVCOL&scname=ADMN_EXAMINATIONS"
        "&PTPPB_GROUPLET_ID=N_SSS_EXAMS&CRefName=ADMN_NAVCOLL_8"
    ),
}

_EXPIRE_RE = re.compile(r"(cmd=expire|cmd=login|sign\s*in\s+to\s+peoplesoft|your\s+session\s+has\s+expired)", re.IGNORECASE)
_NOT_VIEWABLE_RE = re.compile(r"exam\s+timetable\s+is\s+not\s+viewable\s+at\s+this\s+time", re.IGNORECASE)
_TERM_RE = re.compile(r"(?:Term\s*(\d{4})\s*)?(Trimester\s+[A-Za-z/]+\s+\d{4})", re.IGNORECASE)
_DAY_HEADER_RE = re.compile(
    r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+"
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+"
    r"(\d{1,2})\b"
)
_SLOT_RE = re.compile(
    r"(\d{1,2}:\d{2}\s*[AP]M)\s+"
    r"([A-Z]{1,4}\s+[A-Z0-9]{4,8}|[A-Z]{2,5}\d{3,5}[A-Z0-9]?)\s+"
    r"(Lecture|Tutorial|Lab|Laboratory|Practical|Seminar|Workshop|Studio)\s+"
    r"Room:\s*(.*?)\s+Status:\s*(Enrolled|Waitlisted|Dropped)",
    re.IGNORECASE,
)


def is_clic_session_expired(url="", body_text=""):
    return bool(_EXPIRE_RE.search(url or "") or _EXPIRE_RE.search((body_text or "")[:1200]))


def _clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _parse_float(value):
    text = _clean(value).rstrip("%")
    if not text:
        return None
    try:
        return round(float(text), 3)
    except ValueError:
        return None


def extract_term(body_text):
    m = _TERM_RE.search(body_text or "")
    if not m:
        return None
    code, label = m.group(1), _clean(m.group(2))
    return f"{code} - {label}" if code else label


def normalize_course_code(subject_area, catalogue_number=""):
    combined = f"{_clean(subject_area)}{_clean(catalogue_number)}"
    return re.sub(r"\s+", "", combined).upper()


def _strip_fluid_header_prefix(cell, raw_header):
    text = _clean(cell)
    hdr = _clean(raw_header)
    if hdr and text.lower().startswith(hdr.lower()):
        return text[len(hdr):].strip()
    return text


def parse_attendance(headers, rows, *, body_text="", source_url=CLIC_URLS["attendance"], barring_threshold=80.0):
    raw_headers = [_clean(h) for h in (headers or [])]
    norm_headers = [h.lower() for h in raw_headers]
    records = []
    for raw_row in rows or []:
        cells = [_clean(c) for c in raw_row]
        if not any(cells):
            continue
        mapped = {
            norm_headers[i]: _strip_fluid_header_prefix(cells[i], raw_headers[i])
            for i in range(min(len(norm_headers), len(cells)))
        }
        subject_area = mapped.get("subject area", "")
        catalogue = mapped.get("subject/catalogue#", "")
        class_number = mapped.get("class number", "")
        if not (class_number or subject_area or catalogue):
            continue
        current_pct = _parse_float(mapped.get("current attendance %", ""))
        barring_pct = _parse_float(mapped.get("barring process attendance %", ""))
        barring_flag = mapped.get("lecturer's barring list", "")
        at_risk = (current_pct is not None and current_pct < barring_threshold) or barring_flag.lower() in {"y", "yes", "barred"}
        records.append({
            "class_number": class_number,
            "subject_area": subject_area,
            "catalogue_number": catalogue,
            "course_code": normalize_course_code(subject_area, catalogue),
            "course_component": mapped.get("course component", ""),
            "course_description": mapped.get("course description", ""),
            "lecturers_barring_list": barring_flag or None,
            "current_attendance_pct": current_pct,
            "barring_process_attendance_pct": barring_pct,
            "last_updated_by": mapped.get("last updated by", "") or None,
            "last_updated_date": mapped.get("last updated date", "") or None,
            "at_risk": at_risk,
        })
    return {
        "status": "available" if records else "empty",
        "term": extract_term(body_text),
        "barring_threshold_pct": barring_threshold,
        "at_risk_count": sum(1 for r in records if r["at_risk"]),
        "records": records,
        "source_url": source_url,
    }


def parse_class_schedule(body_text, *, source_url=CLIC_URLS["class_schedule"]):
    text = _clean(body_text)
    term = extract_term(text)
    day_matches = list(_DAY_HEADER_RE.finditer(text))
    entries = []
    if day_matches:
        for idx, match in enumerate(day_matches):
            day_name, month_name, day_num = match.group(1), match.group(2), match.group(3)
            start_pos = match.end()
            end_pos = day_matches[idx + 1].start() if idx + 1 < len(day_matches) else len(text)
            segment = text[start_pos:end_pos]
            for slot in _SLOT_RE.finditer(segment):
                entries.append({
                    "day": day_name,
                    "date_label": f"{day_name}, {month_name} {day_num}",
                    "start_time": _clean(slot.group(1)).upper(),
                    "course_code": re.sub(r"\s+", "", slot.group(2)).upper(),
                    "course_component": slot.group(3).capitalize(),
                    "room": _clean(slot.group(4)),
                    "status": slot.group(5).capitalize(),
                })
    else:
        for slot in _SLOT_RE.finditer(text):
            entries.append({
                "day": None,
                "date_label": None,
                "start_time": _clean(slot.group(1)).upper(),
                "course_code": re.sub(r"\s+", "", slot.group(2)).upper(),
                "course_component": slot.group(3).capitalize(),
                "room": _clean(slot.group(4)),
                "status": slot.group(5).capitalize(),
            })
    return {
        "status": "available" if entries else "empty",
        "term": term,
        "records": entries,
        "source_url": source_url,
    }


def parse_exam_timetable(headers, rows, *, body_text="", source_url=CLIC_URLS["examinations"]):
    text = _clean(body_text)
    if _NOT_VIEWABLE_RE.search(text):
        return {
            "status": "not_viewable",
            "term": extract_term(text),
            "message": "Exam timetable is not viewable on CLIC at this time.",
            "records": [],
            "source_url": source_url,
        }
    raw_headers = [_clean(h) for h in (headers or [])]
    norm_headers = [h.lower() for h in raw_headers]
    records = []
    for raw_row in rows or []:
        cells = [_clean(c) for c in raw_row]
        if not any(cells):
            continue
        if norm_headers:
            record = {
                norm_headers[i]: _strip_fluid_header_prefix(cells[i], raw_headers[i])
                for i in range(min(len(norm_headers), len(cells)))
            }
        else:
            record = {"cells": cells}
        records.append(record)
    return {
        "status": "available" if records else "empty",
        "term": extract_term(text),
        "records": records,
        "source_url": source_url,
    }
