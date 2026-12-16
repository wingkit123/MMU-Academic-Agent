"""Normalize offline files and visible Class Search results, never enrollment forms."""
import csv
import hashlib
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import subprocess
import time

from .account_identity import load_pin
from .browser_runtime import node_executable, resolve_cdp_url
from .clic_parser import is_clic_session_expired
from .client import MoodleError
from .private_runtime import load_private, save_private
from .snapshot_backend import _require_local_opt_in
from .snapshot_store import _read_snapshot

DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
CACHE = "offered-classes.dpapi"
COMPONENTS = {"lec": "lecture", "tut": "tutorial", "laboratory": "lab", "practical": "lab"}


def day_name(value):
    day = str(value).strip().upper()
    for short, full in zip(DAYS, "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".upper().split(), strict=True):
        if day in (short, full, short[:2]):
            return short
    raise ValueError("invalid_day")


def minutes(value):
    if type(value) is int and 0 <= value <= 1440:
        return value
    match = re.fullmatch(r"(\d{1,2}):([0-5]\d)\s*([AP]M)?", str(value).strip(), re.I)
    if not match:
        raise ValueError("invalid_time")
    hour, minute, suffix = match.groups()
    h = int(hour)
    if suffix and 1 <= h <= 12:
        h = h % 12 + (12 if suffix.upper() == "PM" else 0)
    elif suffix or h > 23:
        raise ValueError("invalid_time")
    return h * 60 + int(minute)


def _seats(value):
    status = str(value).strip().lower()
    if status in ("", "none", "unknown"):
        return None
    if status in ("closed", "full", "waitlist", "wait list", "waitlisted"):
        return 0
    if status == "open":
        return "open"
    count = re.fullmatch(r"(\d+)\s*(?:of|/)\s*\d+(?:\s*(?:seats?|available))*", status)
    if count:
        return int(count[1])
    if not status.isdecimal():
        raise ValueError("invalid_seats")
    return int(status)


def normalize(rows):
    if isinstance(rows, dict):
        rows = rows.get("sections")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("invalid_sections")
    groups = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid_section")
        course, component, code = (row.get(k) for k in ("course", "component", "section"))
        if not all(isinstance(s, str) and 0 < len(s.strip()) <= 80 for s in (course, component, code)):
            raise ValueError("invalid_section")
        course, component, code = course.strip().upper(), component.strip().lower(), code.strip().upper()
        component = COMPONENTS.get(component, component)
        links = row.get("linked") or {}
        if isinstance(links, str):
            links = json.loads(links)
        if not isinstance(links, dict) or not all(isinstance(k, str) for k in links) or any(not isinstance(v, list) or not all(isinstance(x, str) for x in v)
                                              for v in links.values()):
            raise ValueError("invalid_links")
        links = {COMPONENTS.get(k.lower(), k.lower()): [x.upper() for x in v] for k, v in links.items()}
        section = groups.setdefault((course, component, code),
            dict(course=course, component=component, section=code, linked=links, slots=[]))
        if section["linked"] != links:
            raise ValueError("inconsistent_links")
        slots = row.get("slots", [row])
        if not isinstance(slots, list) or not slots or len(slots) > 32:
            raise ValueError("invalid_slots")
        for item in slots:
            if not isinstance(item, dict):
                raise ValueError("invalid_slot")
            slot = {**row, **item}
            start, end = (minutes(slot.get(k + "_min", slot.get(k))) for k in ("start", "end"))
            if start >= end:
                raise ValueError("invalid_interval")
            meeting = dict(day=day_name(slot.get("day")), start_min=start, end_min=end,
                           building=str(slot.get("building") or "")[:100],
                           room=str(slot.get("room") or "")[:200], lecturer=str(slot.get("lecturer") or "")[:200],
                           seats_open=_seats(slot.get("seats_open", slot.get("status"))))
            if meeting not in section["slots"]:
                if any(clash(meeting, other) for other in section["slots"]):
                    raise ValueError("section_self_clash")
                section["slots"].append(meeting)
    return list(groups.values())


def clash(a, b):
    return a["day"] == b["day"] and a["start_min"] < b["end_min"] and b["start_min"] < a["end_min"]


def _header(cell):
    name = re.sub(r"[^a-z0-9]+", "_", cell.lower()).strip("_")
    return {"course_code": "course", "subject": "course", "class_section": "section", "section_code": "section",
            "instructor": "lecturer", "venue": "room", "type": "component", "class_type": "component",
            "start_time": "start", "end_time": "end", "days_times": "meeting",
            "days_and_times": "meeting", "available_seats": "seats_open", "seats_available": "seats_open",
            "linked_sections": "linked", "linked_section": "linked", "component_type": "component",
            "required_components": "requirements"}.get(name, name)


def parse_tables(tables, *, course=None, requirements=None):
    rows = []
    for table in tables:
        headers = None
        for cells in table:
            names = [_header(c) for c in cells]
            if {"component", "section"} <= set(names) and ("course" in names or course):
                if any(names.count(k) > 1 for k in ("course", "component", "section", "meeting", "linked")):
                    raise ValueError("ambiguous_headers")
                headers = names
                continue
            if not headers or not any(cells):
                continue
            if len(cells) != len(headers):
                raise ValueError("invalid_class_search_row")
            row = dict(zip(headers, cells, strict=False))
            if course and "course" not in row:
                row["course"] = course
            if re.fullmatch(r"[A-Za-z]{2,8}\s+\d{3,6}[A-Za-z]?", row["course"]):
                row["course"] = "".join(row["course"].split())
            if requirements is not None and row.get("requirements"):
                requirements.update(c.strip().lower() for c in re.split(r"[,/+&]", row["requirements"]) if c.strip())
            if row.get("linked") and not row["linked"].lstrip().startswith("{"):
                links = {}
                for part in row["linked"].split(";"):
                    m = re.fullmatch(r"\s*(lecture|lec|tutorial|tut|lab|laboratory|practical)\s*:\s*([\w, /-]+)", part, re.I)
                    if not m:
                        raise ValueError("invalid_links")
                    links.setdefault(m[1].lower(), []).extend(re.split(r"[, /]+", m[2].strip()))
                row["linked"] = links
            if "meeting" in row:
                if not row["meeting"].strip():
                    raise ValueError("invalid_class_search_row")
                for text in row["meeting"].splitlines():
                    match = re.fullmatch(r"([a-zA-Z]+)\s+(.+?)\s*[-–]\s*(.+)", text.strip())
                    if not match:
                        raise ValueError("invalid_class_search_row")
                    day, start, end = match.groups()
                    rows.append(dict(row, day=day, start=start, end=end))
            else:
                rows.append(row)
    if not rows:
        raise ValueError("class_search_required")
    return normalize(rows)


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables, self.text = [], []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("th", "td"):
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append("\n")

    def handle_data(self, value):
        self.text.append(value)
        if self.cell is not None:
            self.cell.append(value)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None and self.tables and self.tables[-1]:
            self.tables[-1][-1].append("".join(self.cell).strip())
            self.cell = None


def parse_html(html):
    parser = _Tables()
    parser.feed(html)
    text = " ".join(parser.text)
    if is_clic_session_expired("", text) or re.search(r"session (has )?expired", text, re.I):
        raise ValueError("clic_session_expired")
    if not re.search(r"class search results|search results for classes", text, re.I):
        raise ValueError("class_search_required")
    return parse_tables(parser.tables)


def import_file(path):
    path = Path(path)
    if path.stat().st_size > 4_000_000:
        raise ValueError("sections_too_large")
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        return normalize(json.loads(text))
    if path.suffix.lower() == ".csv" or "\t" in text or "|" in text:
        delimiter = "," if path.suffix.lower() == ".csv" else "\t" if "\t" in text else "|"
        return parse_tables([list(csv.reader(io.StringIO(text), delimiter=delimiter, skipinitialspace=True))])
    rows = []
    for line in text.splitlines():
        if not line.strip() or re.fullmatch(r"Class Search Results", line.strip(), re.I):
            continue
        match = re.fullmatch(r"(\S+)\s+(\S+)\s+(\S+)\s+(\w+)\s+(\d+:\d\d(?:[AP]M)?)"
                             r"(?:\s*[-–]\s*|\s+)(\d+:\d\d(?:[AP]M)?)(?:\s+(\S+)\s+(.+?)\s+(\S+))?",
                             line.strip(), re.I)
        if not match:
            raise ValueError("invalid_pasted_row")
        rows.append(dict(zip("course component section day start end room lecturer seats_open".split(), match.groups(), strict=True)))
    return normalize(rows)


def _account():
    _require_local_opt_in()
    pin = load_pin()
    snapshot = _read_snapshot(pin)
    if str(snapshot.get("account_id")) != str(pin) or snapshot.get("last_error") == "account_mismatch":
        raise ValueError("account_mismatch")
    if snapshot.get("paused") or not snapshot.get("synced_at"):
        raise ValueError("snapshot_unavailable")
    return pin


def capture():
    pin = _account()
    script = Path(__file__).with_name("offered_classes.mjs")
    try:
        proc = subprocess.run([node_executable(), str(script), resolve_cdp_url()], capture_output=True,
                              timeout=25, encoding="utf-8", check=True)
        result = json.loads(proc.stdout)
    except (subprocess.SubprocessError, ValueError, OSError):
        raise MoodleError("cdp_unavailable", "Check the dedicated browser.") from None
    if result.get("status") != "ok":
        raise MoodleError(result["status"], "Open one signed-in CLIC Class Search results tab or use -InputPath.")
    sections = parse_tables(result["tables"])
    if _account() != pin:
        raise ValueError("account_mismatch")
    payload = dict(sections=sections, captured_at=int(time.time()), source="visible")
    save_private(CACHE, payload, f"MMU offerings v1:{pin}".encode())
    return payload


def _catalog_key(pin, term):
    digest = hashlib.sha256(f"{pin}\n{term}".encode()).hexdigest()
    return f"offered-{digest}.dpapi", f"MMU offerings v2:{digest}".encode()


def search(*, planner=False, courses=None, term=None):
    if not planner and (not courses or not term):
        raise ValueError("courses_and_term_required")
    codes = list(dict.fromkeys(c.strip().upper() for c in courses.split(","))) if courses else []
    if len(codes) > 16 or any(not re.fullmatch(r"[A-Z]{2,8}\d{3,6}[A-Z]?", c) for c in codes):
        raise ValueError("invalid_courses")
    pin = _account()
    try:
        proc = subprocess.run([node_executable(), str(Path(__file__).with_name("planner_search.mjs")), resolve_cdp_url()],
                              input=json.dumps(dict(planner=planner, courses=codes, term=term)), capture_output=True,
                              timeout=220, encoding="utf8", check=True)
        result = json.loads(proc.stdout)
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
        raise MoodleError("collection_failed", "Previous cache retained. Check the CLiC tab and retry.") from exc
    if result.get("status") != "ok":
        raise MoodleError(result["status"], "Capture stopped. Previous cache retained. Check the selected term and session.")
    if term and term != result["term"]:
        raise ValueError("term_mismatch")
    if not result["results"] or (codes and codes != [r["course"] for r in result["results"]]):
        raise ValueError("incomplete_page")
    return merge_catalog(pin, result, "planner" if planner else "search")


def merge_catalog(pin, result, source):
    term = result["term"]
    name, entropy = _catalog_key(pin, term)
    try:
        old = load_private(name, entropy)
    except FileNotFoundError:
        old = {}
    if old and old["identity"] != result["identity"]:
        raise ValueError("account_mismatch")
    entries = {} if source == "planner" else old.get("entries", {}).copy()
    now = int(time.time())
    for batch in result["results"]:
        code, status = batch["course"], batch["status"]
        rows = []
        if status == "ok":
            try:
                declared = set(batch.get("required", []))
                rows = parse_tables(batch["tables"], course=batch.get("detail"), requirements=declared)
            except ValueError as exc:
                if str(exc) not in ("invalid_time", "invalid_class_search_row", "invalid_day") or not re.search(
                        r"\b(?:TBA|TBD|To be announced)\b", str(batch["tables"]), re.I):
                    raise
                status = "time_pending"
            if any(s["course"] != code for s in rows):
                raise ValueError("course_mismatch")
            if rows and all(any(t["seats_open"] == 0 for t in s["slots"]) for s in rows):
                status = "full"
        elif status != "no_offering":
            raise ValueError("incomplete_page")
        entries[code] = dict(status=status, captured_at=now, source=source, sections=rows,
                             required=sorted(declared) if rows else [])
    if _account() != pin:
        raise ValueError("account_mismatch")
    record = dict(identity=result["identity"], term=term, entries=entries, captured_at=now)
    payload = _project(record)
    save_private(name, record, entropy)
    save_private(CACHE, {"term": term}, f"MMU offerings v1:{pin}".encode())
    return payload


def _project(record):
    entries = record["entries"]
    rows = [s for item in entries.values() for s in item["sections"]]
    return dict(sections=normalize(rows) if rows else [], term=record["term"], captured_at=record["captured_at"],
                coverage={k: {f: v[f] for f in ("status", "captured_at", "source", "required")}
                          for k, v in entries.items()})


def cached(term=None):
    pin = _account()
    if term is None:
        payload = load_private(CACHE, f"MMU offerings v1:{pin}".encode())
        if "term" not in payload:
            return dict(sections=normalize(payload["sections"]), captured_at=payload["captured_at"], source="visible")
        term = payload["term"]
    return _project(load_private(*_catalog_key(pin, term)))
