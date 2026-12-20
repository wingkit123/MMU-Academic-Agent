"""Lightweight HTTP-only fast check for urgent MMU eBwise announcements and deadline changes.

Designed to run every 10-15 minutes without launching a browser or running a full deep-sync.
Uses a verified dedicated Chrome/Edge session over HTTPS (`http_direct`) to check:
  1. Active courses' announcement forums (latest discussion ID & modified timestamp).
  2. Upcoming Moodle action events / deadlines (ID & timestart).

Only account-bound DPAPI-encrypted IDs, timestamps and a fingerprint are persisted.
"""
import argparse
import hashlib
import httpx
from urllib.parse import parse_qs, urljoin, urlsplit
from lxml import html, etree
import json
import os
import time
import urllib.error
import urllib.request
import secrets
import win32crypt

from .account_identity import load_pin
from .browser_runtime import validate_cdp_url
from .client import MoodleError
from .snapshot_store import _private_directory, _replace_encrypted, _read_snapshot, _write_lock, _check_acl, _user_sid
from .announcements_store import load_deep_cache
from .ego_runtime import browser_lock, rate_limit_wait
from .http_direct import call_moodle_ajax, extract_cdp_session, _make_client, invalidate_cdp_session
from .local_fs import emit, failure

DEFAULT_ORIGIN = "https://ebwise.mmu.edu.my"
_STATE_FILENAME = "fast-check.bin"


def _entropy(pin):
    return f"MMU fast check v1:{pin}".encode("ascii")


def _load_state(pin):
    path = _private_directory() / _STATE_FILENAME
    if not path.exists():
        return None
    _check_acl(path, _user_sid())
    try:
        with path.open("rb") as stream:
            blob = stream.read(1_000_001)
        if len(blob) > 1_000_000:
            raise ValueError()
        state = json.loads(win32crypt.CryptUnprotectData(blob, _entropy(pin), None, None, 1)[1])
        if not isinstance(state, dict) or state.get("version") != 1:
            raise ValueError()
        return state
    except Exception as exc:
        raise ValueError("fast_check_state_invalid") from exc


def _save_state(pin, state):
    raw = json.dumps(state, separators=(",", ":")).encode()
    blob = win32crypt.CryptProtectData(raw, "MMU fast check", _entropy(pin), None, None, 1)
    if len(blob) > 1_000_000:
        raise ValueError("fast_check_state_too_large")
    _replace_encrypted(_private_directory(), blob, filename=_STATE_FILENAME)


def acknowledge(pin, token):
    with _write_lock(_private_directory()):
        state = _load_state(pin) or {}
        pending = state.get("pending", {})
        if not token or token != pending.get("token") or _read_snapshot(pin)["paused"]:
            raise ValueError("fast_check_receipt_invalid")
        _save_state(pin, pending["state"])


def is_cdp_reachable(cdp_url, timeout=1.5):
    """Fast local probe so fast-check exits cleanly without launching a browser."""
    endpoint = validate_cdp_url(cdp_url)
    try:
        with urllib.request.urlopen(f"{endpoint}/json/version", timeout=timeout) as resp:
            return resp.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def _listing(raw, key):
    try:
        doc = html.fromstring(raw)
    except (ValueError, etree.ParserError) as exc:
        raise MoodleError("invalid_response", "Malformed forum listing.") from exc
    logout = doc.xpath("//a[contains(@href, '/login/logout.php')]/@href")
    if not logout or not all(parse_qs(urlsplit(url).query).get("sesskey") == [key] for url in logout):
        raise MoodleError("session_changed", "Forum session could not be verified.")
    main = doc.xpath("//*[@id='region-main']")
    if len(main) != 1 or not doc.xpath("//*[@id='page-mod-forum-view' or contains(@class,'forumtype-news')]"):
        raise MoodleError("invalid_response", "Forum page was incomplete.")
    found = {}
    for link in main[0].xpath(".//a[contains(@href,'/mod/forum/discuss.php')]"):
        url = urlsplit(urljoin(DEFAULT_ORIGIN, link.get("href")))
        if url.scheme != "https" or url.netloc != "ebwise.mmu.edu.my" or url.path != "/mod/forum/discuss.php":
            continue
        ident = parse_qs(url.query).get("d", [""])[0]
        if not ident.isdecimal() or len(ident) > 16 or ident in found:
            continue
        rows = link.xpath("ancestor::tr[1] | ancestor::*[@data-region='discussion-list-item'][1]")
        dates = rows[0].xpath(".//time/@datetime | .//@data-timestamp") if rows else []
        label = " ".join(link.text_content().split())
        found[ident] = hashlib.sha256(json.dumps([label, dates]).encode()).hexdigest()
        if len(found) >= 10:
            break
    intro_nodes = main[0].xpath(".//*[@id='intro' or contains(@class,'activity-description')]")
    intro_text = " ".join(" ".join(t for node in intro_nodes for t in node.xpath(".//text()")).split())
    if intro_text:
        found["intro"] = hashlib.sha256(intro_text.encode("utf-8")).hexdigest()
    return found


def _forum_rows(pin, endpoint, timeout):
    deep = load_deep_cache(pin)
    forums = list(deep["forums"])
    session = extract_cdp_session(endpoint, DEFAULT_ORIGIN, extract_sesskey=True, force_refresh=True)
    if str(session.get("userid")) != str(pin) or not session.get("sesskey"):
        raise MoodleError("account_mismatch", "The dedicated browser account changed.")
    rows = []
    with _make_client(session["cookies"], timeout=timeout) as client:
        for forum in forums:
            fid = forum["module_id"]
            if type(fid) is not int or fid <= 0:
                raise ValueError("invalid_forum")
            rate_limit_wait()
            with client.stream("GET", DEFAULT_ORIGIN + "/mod/forum/view.php", params={"id": fid},
                               follow_redirects=False) as response:
                if response.status_code == 429:
                    raise MoodleError("rate_limited", "Moodle rate limit reached.")
                if response.is_redirect or response.status_code in {401, 403}:
                    raise MoodleError("login_required", "Sign in to eBwise again.")
                if response.status_code != 200 or "text/html" not in response.headers.get("content-type", ""):
                    raise MoodleError("invalid_response", "Forum page unavailable.")
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 2_500_000:
                        raise ValueError("forum_over_limit")
            for did, marker in _listing(bytes(body).decode("utf-8", "replace"), session["sesskey"]).items():
                rows.append([forum["course_id"], fid, did, marker])
    return deep["active_course_ids"], rows, session["sesskey"]


def _check_session(pin, endpoint, key):
    session = extract_cdp_session(endpoint, DEFAULT_ORIGIN, extract_sesskey=True, force_refresh=True)
    if session.get("sesskey") != key or str(session.get("userid")) != str(pin):
        raise MoodleError("session_changed", "eBwise session changed during check.")


def _compute_fingerprint(forum_rows, deadline_rows):
    payload = {
        "forums": sorted(forum_rows),
        "deadlines": sorted(deadline_rows),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def run_fast_check(*, cdp_url="http://127.0.0.1:9224", origin=DEFAULT_ORIGIN, dry_run=False, timeout=10.0):
    """Run a lightweight HTTP-only check for new eBwise announcements or deadline updates."""
    started = time.monotonic()
    if origin != DEFAULT_ORIGIN:
        raise MoodleError("origin_mismatch", "Only eBwise may be checked.")
    endpoint = validate_cdp_url(cdp_url)

    if not is_cdp_reachable(endpoint):
        return {
            "status": "skipped",
            "reason": "browser_not_running",
            "changed": False,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
        }

    with browser_lock():
        try:
            return _check(load_pin(), endpoint, timeout, started, dry_run)
        except httpx.HTTPError as exc:
            raise MoodleError("request_failed", "Unable to read eBwise.") from exc
        finally:
            invalidate_cdp_session(endpoint, DEFAULT_ORIGIN)


def _check(pin, endpoint, timeout, started, dry_run):
    origin = DEFAULT_ORIGIN
    if _read_snapshot(pin)["paused"]:
        return {"status": "skipped", "reason": "snapshot_paused", "changed": False}

    course_ids, forum_rows, key = _forum_rows(pin, endpoint, timeout)
    latest_discussions = {f"{cid}:{fid}:{did}": marker for cid, fid, did, marker in forum_rows}
    rate_limit_wait()
    now_ts = int(time.time())
    deadlines_resp = call_moodle_ajax(
        origin,
        "core_calendar_get_action_events_by_timesort",
        {"aftereventid": 0, "timesortfrom": now_ts - 86400, "limitnum": 25},
        cdp_url=endpoint,
        expected_user_id=pin,
        timeout=timeout,
    )
    events = deadlines_resp.get("events") if isinstance(deadlines_resp, dict) else None
    if not isinstance(events, list):
        raise MoodleError("invalid_response", "Missing deadlines.")
    deadline_rows = []
    latest_deadlines = {}
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        eid = int(ev.get("id") or 0)
        ts = int(ev.get("timesort") or ev.get("timestart") or 0)
        if eid:
            deadline_rows.append([eid, ts])
            latest_deadlines[str(eid)] = ts

    _check_session(pin, endpoint, key)
    fingerprint = _compute_fingerprint(forum_rows, deadline_rows)
    elapsed_ms = int((time.monotonic() - started) * 1000)

    next_state = {
        "version": 1,
        "checked_at": now_ts,
        "fingerprint": fingerprint,
        "discussions": latest_discussions,
        "deadlines": latest_deadlines,
    }

    token = None
    with _write_lock(_private_directory()):
        if _read_snapshot(pin)["paused"]:
            raise ValueError("snapshot_paused")
        prev = _load_state(pin)
        if prev is None:
            if not dry_run:
                _save_state(pin, next_state)
            return {"status": "baseline", "changed": False, "checked_courses": len(course_ids),
                    "discussions_tracked": len(latest_discussions), "deadlines_tracked": len(latest_deadlines),
                    "elapsed_ms": elapsed_ms}

        new_or_updated_disc = sum(prev["discussions"].get(k) != v for k, v in latest_discussions.items())
        deadline_changes = sum(prev["deadlines"].get(k) != v for k, v in latest_deadlines.items())
        changed = bool(new_or_updated_disc or deadline_changes)
        if not dry_run:
            if changed:
                # A failed refresh must leave the previous successful baseline eligible for retry.
                token = secrets.token_hex(16)
                prev["pending"] = {"token": token, "state": next_state}
                _save_state(pin, prev)
            else:
                _save_state(pin, next_state)

    return {
        "status": "changed" if changed else "unchanged",
        "changed": changed,
        "receipt": token,
        "checked_courses": len(course_ids),
        "new_discussions": new_or_updated_disc,
        "deadline_changes": deadline_changes,
        "elapsed_ms": elapsed_ms,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cdp-url", default=os.environ.get("MMU_CDP_URL", "http://127.0.0.1:9224"))
    parser.add_argument("--ack")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.ack:
            acknowledge(load_pin(), args.ack)
            emit({"status": "acknowledged"})
            return 0
        res = run_fast_check(cdp_url=args.cdp_url, dry_run=args.dry_run)
        emit(res)
        return 0
    except (MoodleError, OSError, ValueError) as exc:
        emit(failure(exc, step="fast-check"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
