"""Fast concurrent HTTP direct-fetch client using in-memory Chrome/Edge CDP cookies."""
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from urllib.parse import quote

import httpx

from .browser_runtime import node_executable, validate_cdp_url
from .clic_parser import is_clic_session_expired
from .client import MoodleError

_PROBE_SCRIPT = Path(__file__).with_name("cdp_session_probe.mjs")
_CACHE_TTL_SEC = 180.0
_LOCK = threading.Lock()
_MEM_CACHE = {}
_SENSITIVE_KEY_RE = re.compile(r"(sesskey|token|password|cookie|privatekey)", re.I)
_SENSITIVE_QS_RE = re.compile(r"([?&](?:sesskey|token|wstoken|password)=)[^&#\s\"']+", re.I)
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"


class _TableTextParser(HTMLParser):
    """Extract primary table headers/rows and readable plain body text from HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_body = False
        self._in_title = False
        self._in_table = 0
        self._in_row = False
        self._cell_tag = None
        self._cell_buf = []
        self._cur_headers = []
        self._cur_rows = []
        self._cur_row_cells = []
        self.tables = []
        self.title_parts = []
        self.body_parts = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in {"script", "style", "noscript"}:
            self._skip_depth += 1
            return
        if t == "title":
            self._in_title = True
        elif t == "body":
            self._in_body = True
        elif t == "br" and self._in_body:
            self.body_parts.append("\n")
        elif t == "table":
            if self._in_table == 0:
                self._cur_headers = []
                self._cur_rows = []
            self._in_table += 1
        elif t == "tr" and self._in_table == 1:
            self._in_row = True
            self._cur_row_cells = []
        elif t in {"th", "td"} and self._in_row:
            self._cell_tag = t
            self._cell_buf = []

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in {"script", "style", "noscript"}:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if t == "title":
            self._in_title = False
        elif t == "body":
            self._in_body = False
        elif t in {"th", "td"} and self._cell_tag == t:
            text = " ".join("".join(self._cell_buf).split())
            if t == "th":
                if text:
                    self._cur_headers.append(text)
            else:
                self._cur_row_cells.append(text)
            self._cell_tag = None
            self._cell_buf = []
            if self._in_body:
                self.body_parts.append(" ")
        elif t == "tr" and self._in_row:
            self._in_row = False
            if any(self._cur_row_cells):
                self._cur_rows.append(self._cur_row_cells)
            self._cur_row_cells = []
            if self._in_body:
                self.body_parts.append("\n")
        elif t in {"div", "p", "li", "h1", "h2", "h3", "h4"} and self._in_body:
            self.body_parts.append("\n")
        elif t == "table" and self._in_table > 0:
            self._in_table -= 1
            if self._in_table == 0:
                self.tables.append((self._cur_headers, self._cur_rows))

    def handle_data(self, data):
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        if self._cell_tag:
            self._cell_buf.append(data)
        if self._in_body:
            self.body_parts.append(data)


def parse_html_snapshot(html_text, url=""):
    parser = _TableTextParser()
    parser.feed(html_text or "")
    parser.close()
    best_headers, best_rows = ([], [])
    for headers, rows in parser.tables:
        if headers and rows:
            best_headers, best_rows = headers, rows
            break
    lines = [" ".join(line.split()) for line in "".join(parser.body_parts).splitlines()]
    body_text = "\n".join(line for line in lines if line)[:40000]
    return {
        "url": url,
        "title": " ".join("".join(parser.title_parts).split()),
        "headers": best_headers,
        "rows": best_rows,
        "body_text": body_text,
    }


def _build_cookie_jar(cookies):
    jar = httpx.Cookies()
    for c in cookies or []:
        name = c.get("name")
        if not name:
            continue
        domain = c.get("domain") or None
        path = c.get("path") or "/"
        jar.set(name, c.get("value", ""), domain=domain, path=path)
    return jar


def _make_client(cookies, timeout=15.0):
    return httpx.Client(
        timeout=timeout,
        follow_redirects=True,
        cookies=_build_cookie_jar(cookies),
        headers={"User-Agent": _USER_AGENT},
    )


def _sanitize_value(val, sesskey):
    encoded = quote(sesskey, safe="")
    variants = tuple({sesskey, encoded, encoded.lower()}) if sesskey else ()

    def _has_secret(s):
        return any(sec in s for sec in variants)

    def _walk(x):
        if isinstance(x, list):
            return [_walk(item) for item in x]
        if isinstance(x, dict):
            return {
                k: _walk(v)
                for k, v in x.items()
                if not _SENSITIVE_KEY_RE.search(str(k)) and not _has_secret(str(k))
            }
        if isinstance(x, str):
            out = x
            for sec in variants:
                out = out.replace(sec, "[redacted]")
            return _SENSITIVE_QS_RE.sub(r"\1[redacted]", out)
        return x

    return _walk(val)


def _format_courseformat_state(raw_data, courseid, sesskey):
    if not isinstance(raw_data, str) or len(raw_data) > 2_000_000:
        raise MoodleError("invalid_response", "Invalid course state payload.")
    try:
        state = json.loads(raw_data)
    except ValueError as exc:
        raise MoodleError("invalid_response", "Invalid course state JSON.") from exc
    if not isinstance(state, dict):
        raise MoodleError("invalid_response", "Invalid course state object.")
    cid = (state.get("course") or {}).get("id")
    if cid not in {courseid, str(courseid)}:
        raise MoodleError("invalid_response", "Course state ID mismatch.")
    cms = state.get("cm")
    if not isinstance(cms, list) or len(cms) > 10000:
        raise MoodleError("invalid_response", "Invalid course modules list.")

    result = {
        "assignments": [],
        "materials": [],
        "coverage": "visible_course_module_metadata_only",
        "complete": False,
    }
    material_types = {"resource", "folder", "url", "page", "book", "imscp"}
    seen = set()
    for cm in cms:
        if not isinstance(cm, dict) or type(cm.get("visible")) is not bool or type(cm.get("uservisible")) is not bool:
            raise MoodleError("invalid_response", "Invalid course module visibility.")
        if not cm["visible"] or not cm["uservisible"]:
            continue
        mod = cm.get("module")
        if not isinstance(mod, str):
            raise MoodleError("invalid_response", "Invalid course module type.")
        if mod != "assign" and mod not in material_types:
            continue
        raw_id = cm.get("id")
        if isinstance(raw_id, str) and re.fullmatch(r"[1-9][0-9]*", raw_id):
            cm_id = int(raw_id)
        elif type(raw_id) is int:
            cm_id = raw_id
        else:
            raise MoodleError("invalid_response", "Invalid course module ID.")
        name = cm.get("name")
        sec_num = cm.get("sectionnumber")
        if cm_id <= 0 or cm_id in seen or not isinstance(name, str) or len(name) > 4096 or type(sec_num) is not int or sec_num < 0:
            raise MoodleError("invalid_response", "Invalid course module metadata.")
        seen.add(cm_id)
        bucket = "assignments" if mod == "assign" else "materials"
        result[bucket].append({
            "id": cm_id,
            "name": _sanitize_value(name, sesskey),
            "module": mod,
            "sectionnumber": sec_num,
        })
    return result


def invalidate_cdp_session(cdp_url, origin):
    key = f"{validate_cdp_url(cdp_url)}|{origin.rstrip('/')}"
    with _LOCK:
        _MEM_CACHE.pop(key, None)


def _probe_cdp_via_node(cdp_url, origin, *, extract_sesskey=False, timeout=15):
    endpoint = validate_cdp_url(cdp_url)
    exe = node_executable()
    cfg = {"cdpUrl": endpoint, "origin": origin, "extractSesskey": bool(extract_sesskey)}
    script_url = _PROBE_SCRIPT.resolve().as_uri()
    wrapper_src = f"globalThis.__MMU_SESSION_PROBE_CFG__ = {json.dumps(cfg)};\nawait import({json.dumps(script_url)});\n"
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", encoding="utf-8", delete=False) as tf:
        tf.write(wrapper_src)
        wrapper_path = tf.name
    try:
        proc = subprocess.run(
            [exe, wrapper_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise MoodleError("cdp_unavailable", "CDP session probe timed out.") from exc
    finally:
        try:
            os.unlink(wrapper_path)
        except OSError:
            pass
    for line in reversed((proc.stdout or "").splitlines()):
        stripped = line.strip()
        if stripped.startswith("MMU_SESSION_PROBE:"):
            try:
                payload = json.loads(stripped[len("MMU_SESSION_PROBE:"):])
            except ValueError as exc:
                raise MoodleError("cdp_unavailable", "CDP session probe returned invalid JSON.") from exc
            if payload.get("status") != "ok":
                err = payload.get("status") or "cdp_unavailable"
                raise MoodleError(err, f"Could not read browser session ({err}).")
            return payload
    raise MoodleError("cdp_unavailable", "CDP session probe did not return a valid payload.")


def extract_cdp_session(cdp_url, origin, *, extract_sesskey=False, force_refresh=False):
    endpoint = validate_cdp_url(cdp_url)
    norm_origin = origin.rstrip("/")
    key = f"{endpoint}|{norm_origin}"
    now = time.time()

    if not force_refresh:
        with _LOCK:
            entry = _MEM_CACHE.get(key)
            if entry and (now - float(entry.get("ts", 0))) < _CACHE_TTL_SEC:
                if not extract_sesskey or entry.get("sesskey"):
                    return entry

    probed = _probe_cdp_via_node(endpoint, norm_origin, extract_sesskey=extract_sesskey)
    cookies = probed.get("cookies") or []
    if not any(c.get("name") for c in cookies):
        raise MoodleError("login_required", f"No session cookies found for {norm_origin}. Please sign in.")
    entry = {
        "ts": now,
        "cookies": cookies,
        "sesskey": probed.get("sesskey"),
        "userid": probed.get("userid"),
    }
    with _LOCK:
        _MEM_CACHE[key] = entry
    return entry


def call_moodle_ajax(origin, function, params, *, cdp_url, expected_user_id=None, timeout=15.0):
    """Execute an allowlisted Moodle AJAX call directly over pooled HTTPS."""
    norm_origin = origin.rstrip("/")
    for attempt in range(2):
        session = extract_cdp_session(cdp_url, norm_origin, extract_sesskey=True, force_refresh=(attempt > 0))
        sesskey = session.get("sesskey")
        if not sesskey:
            raise MoodleError("login_required", "Moodle sesskey is missing; open eBwise in the dedicated browser.")
        if expected_user_id is not None:
            if session.get("userid") is None:
                raise MoodleError("account_unverified", "Signed-in eBwise user ID could not be verified.")
            if str(session["userid"]) != str(expected_user_id):
                raise MoodleError("account_mismatch", "Signed-in eBwise user does not match the bound account.")

        with _make_client(session["cookies"], timeout=timeout) as client:
            resp = client.post(
                f"{norm_origin}/lib/ajax/service.php",
                params={"sesskey": sesskey, "info": function}, follow_redirects=False,
                headers={"Content-Type": "application/json"},
                json=[{"index": 0, "methodname": function, "args": params or {}}],
            )
        if resp.status_code == 429:
            raise MoodleError("rate_limited", "Moodle rate limit reached.")
        if resp.status_code in {401, 403} or 300 <= resp.status_code < 400:
            invalidate_cdp_session(cdp_url, norm_origin)
            continue
        if resp.status_code >= 400:
            raise MoodleError("moodle_error", f"Moodle HTTP {resp.status_code}")
        try:
            body = resp.json()
        except ValueError:
            invalidate_cdp_session(cdp_url, norm_origin)
            continue
        if not isinstance(body, list) or len(body) != 1 or not isinstance(body[0], dict):
            raise MoodleError("invalid_response", "Unexpected Moodle AJAX response.")
        first = body[0]
        if first.get("error"):
            exc = first.get("exception") if isinstance(first.get("exception"), dict) else {}
            code = str(exc.get("errorcode") or "").lower()
            if code in {"invalidsesskey", "requireloginerror", "notloggedin", "invalidsession", "servicerequireslogin"}:
                invalidate_cdp_session(cdp_url, norm_origin)
                if attempt == 0:
                    continue
                raise MoodleError("login_required", "Moodle session expired. Please reload and sign in.")
            raise MoodleError("moodle_error", "Moodle returned an error.")
        raw_data = first.get("data")
        if function == "core_courseformat_get_state":
            return _format_courseformat_state(raw_data, (params or {}).get("courseid"), sesskey)
        if not isinstance(raw_data, dict):
            raise MoodleError("invalid_response", "Unexpected Moodle AJAX data shape.")
        return _sanitize_value(raw_data, sesskey)
    raise MoodleError("login_required", "Moodle session expired. Please reload and sign in.")


def fetch_clic_sections(urls, sections, *, cdp_url, timeout=15.0):
    """Concurrently fetch enabled CLIC HTML pages via HTTPS using Chrome cookies."""
    origin = "https://clic.mmu.edu.my"
    session = extract_cdp_session(cdp_url, origin, extract_sesskey=False)
    enabled = [(name, urls[name]) for name in ("attendance", "class_schedule", "examinations") if sections.get(name, True) and name in urls]
    if not enabled:
        return {}

    def _fetch_one(item):
        name, url = item
        with _make_client(session["cookies"], timeout=timeout) as client:
            resp = client.get(url)
        if resp.status_code >= 400:
            raise MoodleError("clic_http_error", f"CLIC HTTP {resp.status_code} while reading {name}.")
        snap = parse_html_snapshot(resp.text, url=str(resp.url))
        if is_clic_session_expired(snap["url"], snap["body_text"]):
            raise MoodleError("clic_session_expired", f"CLIC session expired while reading {name}.")
        return name, snap

    results = {}
    with ThreadPoolExecutor(max_workers=len(enabled)) as pool:
        for name, snap in pool.map(_fetch_one, enabled):
            results[name] = snap
    return results
