"""Plain-text terminal output for `mmu.cmd`.

Commands print one JSON line for scripts and the MCP server. When a person runs `mmu.cmd` in a
terminal, this wrapper runs the same module and turns each JSON line into short readable text.
Everything else (prompts, progress, plain text) passes through unchanged.

Usage:
  python -m mmu_agent.cli_human <action> -m <module> [args...]   run a module, render its JSON
  python -m mmu_agent.cli_human --render <action>                render JSON lines read from stdin
"""
import io
import json
import runpy
import sys
from datetime import datetime

_LABELS = {
    "refresh": "eBwise refresh",
    "deep-sync": "Course deep sync",
    "clic-sync": "CLiC sync",
    "outlook-sync": "Outlook sync",
    "teams-sync": "Teams sync",
    "fast-check": "Fast check",
    "dashboard": "Dashboard",
    "calendar-sync": "Google Calendar",
    "calendar-auth": "Google Calendar",
    "export-ics": "Calendar export",
    "schedule": "Background sync",
    "start-browser": "Dedicated browser",
    "browser-status": "Dedicated browser",
    "verify-account": "Account check",
    "enroll": "Account binding",
    "set-language": "Language",
    "set-week1": "Week 1",
}

_HIDDEN_KEYS = {
    "status", "browser_backend", "teams_origin", "outlook_origin", "clic_origin", "origin", "calendar_id",
    "preview_hash", "sync_key", "event_id", "run_id", "fingerprint", "write_gate", "remote_comparison",
    "remote_search_truncated", "events", "items", "transport", "step", "error", "message", "hint",
    "next_step", "writes_performed", "week1_estimated", "event_reminders",
}
_FAIL_STATUSES = {"unavailable", "blocked", "error", "failed", "login_required"}


def _label(action):
    return _LABELS.get(action) or action.replace("-", " ").capitalize()


def _words(key):
    text = key.replace("_", " ").strip()
    for suffix in (" count",):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
    return text[:1].upper() + text[1:]


def _when(value):
    try:
        return datetime.fromtimestamp(int(value)).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError, TypeError):
        return str(value)


def _short_time(value):
    text = str(value or "")
    if len(text) >= 16 and text[4:5] == "-" and "T" in text:
        return text[5:16].replace("-", "/").replace("T", " ")
    return text


def _scalar(key, value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    looks_like_time = key.endswith(("_at", "_sync", "_attempt", "_time")) or key in {"synced", "timestamp"}
    if isinstance(value, (int, float)) and looks_like_time and 1_000_000_000 <= value <= 9_999_999_999:
        return _when(value)
    return str(value)


def _generic(action, payload):
    status = payload.get("status")
    title = _label(action)
    if status == "dry_run":
        lines = [f"{title} preview (nothing saved):"]
    elif status in {None, "ok", "connected", "done", "already_running", "started"}:
        lines = [f"{title}: done."]
    else:
        lines = [f"{title}: {str(status).replace('_', ' ')}."]
    for key, value in payload.items():
        if key in _HIDDEN_KEYS or value is None or value == "" or value == [] or value == {}:
            continue
        if isinstance(value, dict):
            parts = [f"{_words(k)} {_scalar(k, v)}" for k, v in value.items()
                     if not isinstance(v, (dict, list)) and v not in (None, "")]
            if parts:
                lines.append(f"  {_words(key)}: " + ", ".join(parts[:6]))
            continue
        if isinstance(value, list):
            if all(isinstance(v, (str, int, float)) for v in value):
                shown = ", ".join(str(v) for v in value[:5]) + (" ..." if len(value) > 5 else "")
                lines.append(f"  {_words(key)}: {shown}")
            else:
                lines.append(f"  {_words(key)}: {len(value)}")
            continue
        lines.append(f"  {_words(key)}: {_scalar(key, value)}")
    if payload.get("next_step"):
        lines.append(f"  Next: {payload['next_step']}")
    return lines


def _error(action, payload):
    reason = payload.get("message") or payload.get("reason") or payload.get("error") or payload.get("status")
    reason = str(reason or "unknown problem")
    if "_" in reason and " " not in reason:
        reason = reason.replace("_", " ")
    lines = [f"{_label(action)} failed: {reason}"]
    code = payload.get("error")
    if code and str(code) not in reason and str(code).replace("_", " ") not in reason:
        lines.append(f"  Code: {code}")
    if payload.get("hint"):
        lines.append(f"  Next: {payload['hint']}")
    elif payload.get("next_step"):
        lines.append(f"  Next: {payload['next_step']}")
    return lines


def _event_lines(events, limit=10):
    lines = []
    for event in events[:limit]:
        verb = {"create": "New", "update": "Changed"}.get(event.get("action"), "")
        when = _short_time(event.get("start"))
        lines.append(f"  {verb:<8}{when:<12} {event.get('summary', '')}".rstrip())
    if len(events) > limit:
        lines.append(f"  ... and {len(events) - limit} more")
    return lines


def _calendar_sync(payload):
    status = payload.get("status")
    if status == "cancelled":
        return ["Cancelled. Nothing was written to Google Calendar."]
    if status == "up_to_date":
        return [f"Google Calendar is up to date ({payload.get('skipped_count', 0)} events unchanged)."]
    if status == "dry_run" and "remote_comparison" in payload:
        comp = payload.get("remote_comparison") or {}
        changes = [e for e in payload.get("events") or [] if e.get("action") not in {None, "skip"}]
        lines = [f"Google Calendar preview: {comp.get('would_create', 0)} new, {comp.get('would_update', 0)} changed, "
                 f"{comp.get('would_skip', 0)} unchanged. Nothing was written."]
        lines += _event_lines(changes)
        if payload.get("event_notifications"):
            lines.append(f"  Notifications on each event: {payload['event_notifications']}")
        gate = payload.get("write_gate") or {}
        if gate.get("reason") == "event_reminders_unsupported_provider":
            lines.append(f"  Writing is blocked: {gate.get('hint')}")
        if payload.get("review_required"):
            lines.append("  Some items need your review before they can be written.")
        return lines
    if status == "ok" and "created_count" in payload:
        lines = [f"Google Calendar updated: {payload.get('created_count', 0)} new, {payload.get('updated_count', 0)} changed, "
                 f"{payload.get('skipped_count', 0)} unchanged."]
        for verb, key in (("New", "created"), ("Changed", "updated")):
            for item in (payload.get(key) or [])[:10]:
                lines.append(f"  {verb:<8}{item.get('summary', '')}")
        if payload.get("auto_write_authorized"):
            lines.append("  Automatic updates after each background sync: on.")
        return lines
    return None


def _calendar_auth(payload):
    status = payload.get("status")
    if status == "connected":
        return ["Google Calendar connected. No events were written."]
    if status == "logged_out":
        return ["Google Calendar disconnected on this PC. Automatic updates are off."]
    if status == "ok" and "provider" in payload:
        state = "connected" if payload.get("stored") and payload.get("refreshable") else "not connected"
        return [f"Google Calendar: {state} (provider: {payload.get('provider')})."]
    return None


def _teams(payload):
    if payload.get("status") not in {"ok", "dry_run"}:
        return None
    teams = ", ".join(payload.get("teams_scanned") or []) or "none found"
    head = "Teams preview (nothing saved)" if payload.get("status") == "dry_run" else "Teams synced"
    return [f"{head}: {payload.get('items_count', 0)} posts, {payload.get('new_academic_count', 0)} new course updates.",
            f"  Teams checked: {teams}"]


def _schedule(payload):
    if isinstance(payload.get("steps"), list):
        status = str(payload.get("status") or "unknown").replace("_", " ")
        lines = [f"Background sync: {status}."]
        for step in payload["steps"]:
            if not isinstance(step, dict):
                continue
            name = str(step.get("step") or "unknown").replace("-", " ")
            state = str(step.get("status") or "unknown").replace("_", " ")
            details = []
            for key in ("created_count", "updated_count", "skipped_count"):
                if isinstance(step.get(key), int):
                    details.append(f"{_words(key)} {step[key]}")
            for key in ("error", "reason", "failed_step"):
                if step.get(key):
                    details.append(str(step[key]).replace("_", " ").replace("-", " "))
            if step.get("events_may_exist_in_calendar"):
                details.append("check Google Calendar before retrying")
            suffix = f" ({'; '.join(details)})" if details else ""
            lines.append(f"  {name}: {state}{suffix}")
        if payload.get("hint") and status != "ok":
            lines.append(f"  Next: {payload['hint']}")
        return lines
    if payload.get("status") not in {"ok", "installed", "registered"}:
        return None
    lines = ["Background sync is installed."]
    if payload.get("next_run_time"):
        lines.append(f"  Next run: {_short_time(payload['next_run_time']) or payload['next_run_time']}")
    return lines


def _release_note_lines(payload, heading):
    notes = payload.get("release_notes")
    if isinstance(notes, str):
        notes = [notes]
    if not isinstance(notes, list):
        return []
    shown = []
    for note in notes[:3]:
        if isinstance(note, str):
            text = " ".join(note.split())[:120]
            if text:
                shown.append(f"    - {text}")
    return [heading, *shown] if shown else []


def _update(payload):
    status = payload.get("status")
    if status == "up_to_date":
        return [f"You have the newest version ({payload.get('current')})."]
    if status == "cancelled":
        return ["Update cancelled. Nothing changed."]
    if status == "ok" and "update_available" in payload:
        if payload.get("update_available"):
            return [f"New version {payload.get('latest')} is ready (you have {payload.get('current')}).",
                    *_release_note_lines(payload, "  What's new:"),
                    r"  Install it: .\mmu.cmd update"]
        return [f"You have the newest version ({payload.get('current')})."]
    if status == "updated":
        lines = [f"Updated {payload.get('previous')} -> {payload.get('current')}.",
                 *_release_note_lines(payload, "  What's new:"),
                 f"  New folder: {payload.get('install_path')}",
                 f"  Use from now on: {payload.get('install_path')}\\mmu.cmd"]
        if payload.get("schedule_moved"):
            lines.append("  Background sync now runs the new version.")
        lines += ["  AI assistant (one time): set the MCP command to",
                  f"    {payload.get('mcp_python')}",
                  "  This path stays the same for future updates.",
                  f"  Old folder still works as a fallback: {payload.get('previous_path')}"]
        return lines
    return None


def _fast_check(payload):
    if payload.get("status") != "changed":
        return None
    discussions = payload.get("new_discussions") if isinstance(payload.get("new_discussions"), int) else 0
    deadlines = payload.get("deadline_changes") if isinstance(payload.get("deadline_changes"), int) else 0
    lines = [f"Fast check: {discussions + deadlines} eBwise change(s) found "
             f"({discussions} announcement, {deadlines} deadline)."]
    changes = payload.get("changes") if isinstance(payload.get("changes"), list) else []
    shown = 0
    for item in changes[:5]:
        if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
            continue
        verb = "New" if item.get("change") == "new" else "Changed"
        kind = {"deadline": "deadline", "forum_description": "forum description"}.get(item.get("kind"), "announcement")
        course = item.get("course") if isinstance(item.get("course"), str) and item["course"].strip() else ""
        prefix = f"[{course[:24]}] " if course else ""
        lines.append(f"  {verb} {kind}: {prefix}{' '.join(item['title'].split())[:80]}")
        shown += 1
    more = discussions + deadlines - shown
    if shown and more > 0:
        lines.append(f"  ... and {more} more")
    lines.append(r"  Next: .\mmu.cmd refresh, then .\mmu.cmd deep-sync, then .\mmu.cmd dashboard")
    return lines


_RENDERERS = {
    "update": _update,
    "fast-check": _fast_check,
    "calendar-sync": _calendar_sync,
    "calendar-auth": _calendar_auth,
    "teams-sync": _teams,
    "schedule": _schedule,
}


def render(action, payload):
    status = payload.get("status")
    if action == "schedule" and isinstance(payload.get("steps"), list):
        return _schedule(payload)
    if payload.get("error") or status in _FAIL_STATUSES:
        return _error(action, payload)
    special = _RENDERERS.get(action)
    lines = special(payload) if special else None
    return lines if lines is not None else _generic(action, payload)


class _JsonToText(io.TextIOBase):
    """Line filter: JSON object lines become readable text; other text passes through as written."""

    def __init__(self, raw, action):
        self._raw = raw
        self._action = action
        self._buf = ""

    def write(self, text):
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._line(line)
        return len(text)

    def _line(self, line):
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                payload = json.loads(stripped)
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                for out in render(self._action, payload):
                    self._raw.write(out + "\n")
                return
        self._raw.write(line + "\n")

    def flush(self):
        # A partial line is a prompt waiting for input; show it now unless it may be JSON still arriving.
        if self._buf and not self._buf.lstrip().startswith("{"):
            self._raw.write(self._buf)
            self._buf = ""
        self._raw.flush()

    def finish(self):
        if self._buf:
            self._line(self._buf)
            self._buf = ""
        self._raw.flush()

    def isatty(self):
        return self._raw.isatty()

    def fileno(self):
        return self._raw.fileno()

    def writable(self):
        return True

    @property
    def encoding(self):
        return getattr(self._raw, "encoding", "utf-8")

    @property
    def errors(self):
        return getattr(self._raw, "errors", "strict")


def _run_module(action, module, args):
    out, err = _JsonToText(sys.stdout, action), _JsonToText(sys.stderr, action)
    sys.stdout, sys.stderr = out, err
    sys.argv = [module, *args]
    try:
        runpy.run_module(module, run_name="__main__", alter_sys=True)
    finally:
        out.finish()
        err.finish()
        sys.stdout, sys.stderr = out._raw, err._raw


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 2 and argv[0] == "--render":
        out = _JsonToText(sys.stdout, argv[1])
        for line in sys.stdin:
            out.write(line)
        out.finish()
        return 0
    if len(argv) < 3 or argv[1] != "-m":
        print("usage: cli_human <action> -m <module> [args...] | cli_human --render <action>", file=sys.stderr)
        return 2
    _run_module(argv[0], argv[2], argv[3:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
