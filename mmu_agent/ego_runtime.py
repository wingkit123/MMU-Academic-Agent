"""Cross-process control for the dedicated local Ego bridge."""
from contextlib import contextmanager
import json
import os
import re
from pathlib import Path
import time
import msvcrt
from .client import MoodleError
from .local_fs import atomic_write_json


DESIGNATED_SPACE = os.environ.get("MMU_EGO_SPACE_NAME", "MMU Academic")
DESIGNATED_SPACE_ID = int(os.environ.get("MMU_EGO_SPACE_ID", "2"))
DESIGNATED_PROFILE_ID = os.environ.get("MMU_EGO_PROFILE_ID", "Profile 1")
DESIGNATED_BINDING = {"id": DESIGNATED_SPACE_ID, "profileId": DESIGNATED_PROFILE_ID, "name": DESIGNATED_SPACE}
DEDICATED_READ_MARKER = "Dedicated read-only Ego operation in progress or interrupted.\n"


def runtime_dir(*, create=True):
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise MoodleError("local_storage_unavailable", "LOCALAPPDATA is required for browser runtime state.")
    path = Path(base) / "MMU-Academic-Agent" / "runtime"
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def browser_lock(timeout=30, *, allow_recovery=False):
    path = runtime_dir() / "ego.lock"
    with path.open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        deadline = time.monotonic() + timeout
        while True:
            try:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise MoodleError("browser_busy", "The dedicated browser is busy; try again later.") from None
                time.sleep(0.05)
        try:
            if not allow_recovery and ((runtime_dir() / "recovery-required").exists() or (runtime_dir() / "shared-archive-intent.json").exists()):
                raise MoodleError("recovery_required", "A previous browser operation timed out. Stop and inspect the dedicated Task Space before recovery.")
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def mark_operation(*, dedicated_read=False):
    text = DEDICATED_READ_MARKER if dedicated_read else "Browser operation in progress or interrupted; manual recovery may be required.\n"
    (runtime_dir() / "recovery-required").write_text(text, encoding="utf-8")


def mark_timeout(*, dedicated_read=False):
    mark_operation(dedicated_read=dedicated_read)


def clear_operation():
    (runtime_dir() / "recovery-required").unlink(missing_ok=True)


def rate_limit_wait(interval=0.25):
    """Call only while holding browser_lock; timestamps contain no course data."""
    path = runtime_dir() / "last-request"
    try:
        previous = float(path.read_text(encoding="ascii"))
    except (FileNotFoundError, ValueError):
        previous = 0.0
    now = time.monotonic()
    if 0 <= now - previous < interval:
        time.sleep(interval - (now - previous))
    path.write_text(str(time.monotonic()), encoding="ascii")


def dedicated_profile_id():
    import json
    try:
        profile = json.loads((runtime_dir() / "dedicated-profile.json").read_text(encoding="utf-8-sig"))
        profile_id = profile["id"]
        if profile.get("name") != "MMU Academic" or not isinstance(profile_id, str) or not profile_id:
            raise ValueError()
        return profile_id
    except (OSError, ValueError, KeyError, TypeError):
        raise MoodleError("profile_not_configured", "Dedicated Ego profile identity is not configured.") from None


def validate_designated_binding(item):
    if not isinstance(item, dict) or set(item) != {"id", "profileId", "name"}:
        raise MoodleError("space_mismatch", "The exact designated Ego Space binding could not be verified.")
    if type(item["id"]) is not int or item["id"] != DESIGNATED_SPACE_ID:
        raise MoodleError("space_mismatch", "The exact designated Ego Space binding could not be verified.")
    if item["profileId"] != DESIGNATED_PROFILE_ID or not isinstance(item["name"], str) or not item["name"].strip():
        raise MoodleError("space_mismatch", "The exact designated Ego Space binding could not be verified.")
    explicit_name = os.environ.get("MMU_EGO_SPACE_NAME")
    if explicit_name:
        valid_name = item["name"] == explicit_name
    else:
        valid_name = item["name"] == DESIGNATED_SPACE or item["name"].startswith(f"{DESIGNATED_SPACE} ")
    if not valid_name:
        raise MoodleError("space_mismatch", "The exact designated Ego Space binding could not be verified.")
    return item


def designated_binding():
    import json
    try:
        path = runtime_dir() / "designated-space.json"
        return validate_designated_binding(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        raise MoodleError("space_not_configured", "The designated agent-owned Ego Space must be verified locally.") from None


def store_designated_binding(item):
    validate_designated_binding(item)
    path = runtime_dir() / "designated-space.json"
    try:
        if path.exists():
            if designated_binding() != item:
                raise MoodleError("space_mismatch", "An existing Ego Space binding conflicts with the verified Space.")
            return
        atomic_write_json(path, item)
    except OSError:
        raise MoodleError("local_storage_unavailable", "The designated Space binding could not be saved.") from None


def user_space_binding():
    import json
    try:
        binding = json.loads((runtime_dir() / "user-space-2.json").read_text(encoding="utf-8-sig"))
        if type(binding.get("id")) is not int or binding["id"] != 2 or not isinstance(binding.get("profileId"), str) or not binding["profileId"]:
            raise ValueError()
        return binding
    except (OSError, ValueError, TypeError, AttributeError):
        raise MoodleError("space_not_configured", "User-selected Space 2 is not bound locally.") from None


def hold_user_space2():
    (runtime_dir() / "space2-user-control").write_text("User or another agent has control; wait for explicit return.\n", encoding="utf-8")

def hold_shared_session():
    (runtime_dir() / "shared-user-control").write_text("Shared task space control changed; explicit recovery required.\n", encoding="utf-8")


def hold_dedicated_space():
    (runtime_dir() / "dedicated-session-review").write_text("Dedicated Moodle session requires explicit handoff and resume.\n", encoding="utf-8")


def clear_dedicated_space_review():
    (runtime_dir() / "dedicated-session-review").unlink(missing_ok=True)


def shared_space_binding():
    import json
    import re
    try:
        source = user_space_binding()
        item = json.loads((runtime_dir() / "shared-space.json").read_text(encoding="utf-8-sig"))
        if (set(item) != {"id", "profileId", "name"} or type(item.get("id")) is not int or item["id"] <= 0 or item["id"] == 2
                or item.get("profileId") != source["profileId"]
                or not isinstance(item.get("name"), str)
                or not re.fullmatch(r"MMU Academic shared-[0-9a-f]{32}", item["name"])):
            raise ValueError()
        return item
    except (OSError, ValueError, TypeError, AttributeError):
        raise MoodleError("space_not_configured", "Shared-session task space is not bound locally.") from None


USER_PREFERENCES_VERSION = 2

DEFAULT_CALENDAR_ID = "primary"
MAX_CALENDAR_ID_LENGTH = 254
REMINDER_PROFILES = ("active", "balanced", "quiet")
DEFAULT_REMINDER_PROFILE = "active"
# Google calendar IDs look like "primary", "name@gmail.com" or "abc123@group.calendar.google.com".
_CALENDAR_ID_RE = re.compile(r"[A-Za-z0-9._%+\-@#]+")


def normalize_calendar_id(value):
    """Return a safe Google Calendar ID, or None when the value is not usable."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > MAX_CALENDAR_ID_LENGTH or not _CALENDAR_ID_RE.fullmatch(text):
        return None
    return DEFAULT_CALENDAR_ID if text.lower() == DEFAULT_CALENDAR_ID else text


def normalize_reminder_profile(value):
    """Return one of REMINDER_PROFILES, or None when the value is not a known profile."""
    if not isinstance(value, str) or len(value) > 32:
        return None
    text = value.strip().lower()
    return text if text in REMINDER_PROFILES else None


# Google Calendar notifications on each MMU event (Calendar API reminders.overrides).
# None (unset): send no reminders field, so Google applies the calendar's own default notifications,
# exactly as before this setting existed. "default": say so explicitly (reminders.useDefault=true).
# A list: 1-5 different minute offsets before the event start, 0 = when the event starts.
EVENT_REMINDERS_DEFAULT = "default"
MAX_EVENT_REMINDERS = 5
MAX_EVENT_REMINDER_MINUTES = 40320  # 4 weeks, the Google Calendar API limit
EVENT_REMINDER_PRESETS = (("7 days before", 7 * 1440), ("3 days before", 3 * 1440), ("1 day before", 1440),
                          ("30 minutes before", 30), ("When the event starts", 0))
_REMINDER_UNIT_MINUTES = {"d": 1440, "h": 60, "m": 1}
_REMINDER_TOKEN_RE = re.compile(r"(\d{1,5})\s*([dhm]?)")


def normalize_event_reminders(value):
    """Return "default", a sorted list of 1-5 distinct minute offsets (largest first), or None when unusable."""
    if isinstance(value, str):
        return EVENT_REMINDERS_DEFAULT if value.strip().lower() == EVENT_REMINDERS_DEFAULT else None
    if not isinstance(value, (list, tuple)):
        return None
    minutes = set()
    for item in value:
        if type(item) is not int or not 0 <= item <= MAX_EVENT_REMINDER_MINUTES:
            return None
        minutes.add(item)
    if not 1 <= len(minutes) <= MAX_EVENT_REMINDERS:
        return None
    return sorted(minutes, reverse=True)


def parse_event_reminders(text):
    """Parse "7d,3d,1d,30m,0" style text (d = days, h = hours, m or no unit = minutes) or "default".

    Raises MoodleError("invalid_arguments") with a readable reason; never returns None."""
    raw = str(text or "").strip()
    if raw.lower() == EVENT_REMINDERS_DEFAULT:
        return EVENT_REMINDERS_DEFAULT
    tokens = [t for t in re.split(r"[,;\s]+", raw.lower()) if t]
    if not tokens:
        raise MoodleError("invalid_arguments", "Give 1 to 5 reminder times, for example 7d,1d,30m,0, or default.")
    minutes = []
    for token in tokens:
        match = _REMINDER_TOKEN_RE.fullmatch(token)
        if not match:
            raise MoodleError("invalid_arguments", f"'{token}' is not a reminder time. Use a number with d, h or m, for example 2d, 4h or 15m.")
        value = int(match.group(1)) * _REMINDER_UNIT_MINUTES[match.group(2) or "m"]
        if value > MAX_EVENT_REMINDER_MINUTES:
            raise MoodleError("invalid_arguments", f"'{token}' is more than 4 weeks (40320 minutes), the Google Calendar limit.")
        minutes.append(value)
    result = normalize_event_reminders(minutes)
    if result is None:
        raise MoodleError("invalid_arguments", f"Google Calendar allows at most {MAX_EVENT_REMINDERS} different reminders per event.")
    return result


def format_event_reminder(minutes):
    if minutes == 0:
        return "at start"
    for unit, size in (("d", 1440), ("h", 60)):
        if minutes % size == 0:
            return f"{minutes // size}{unit} before"
    return f"{minutes}m before"


def describe_event_reminders(value):
    """Short English description for menus and previews."""
    if value is None:
        return "calendar default (not set)"
    if value == EVENT_REMINDERS_DEFAULT:
        return "calendar default"
    return ", ".join(format_event_reminder(m) for m in value)


DEFAULT_USER_PREFERENCES = {
    "version": USER_PREFERENCES_VERSION,
    "clic": {
        "attendance": True,
        "class_schedule": True,
        "examinations": True,
    },
    "outlook": True,
    "teams": True,
    "schedule": True,
    "fast_check": False,
    "calendar_sync": False,
    "calendar": {
        "enabled": False,
        "connected": False,
        "manual_write_confirmed": False,
        "auto_write_authorized": False,
        "legacy_paused": False,
        "calendar_id": DEFAULT_CALENDAR_ID,
        "reminder_profile": DEFAULT_REMINDER_PROFILE,
        "event_reminders": None,
    },
}

_CALENDAR_FLAG_KEYS = ("enabled", "connected", "manual_write_confirmed", "auto_write_authorized", "legacy_paused")


def load_user_preferences():
    """Return versioned user module preferences merged over defaults.

    Legacy v1 files (no version or version < 2) preserve read-only module selections
    but pause automatic Google Calendar writes until explicitly re-confirmed.
    """
    prefs = {
        "version": USER_PREFERENCES_VERSION,
        "clic": dict(DEFAULT_USER_PREFERENCES["clic"]),
        "outlook": DEFAULT_USER_PREFERENCES["outlook"],
        "teams": DEFAULT_USER_PREFERENCES["teams"],
        "schedule": DEFAULT_USER_PREFERENCES["schedule"],
        "fast_check": DEFAULT_USER_PREFERENCES["fast_check"],
        "calendar_sync": False,
        "calendar": dict(DEFAULT_USER_PREFERENCES["calendar"]),
    }
    path = runtime_dir(create=False) / "user-preferences.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return prefs
    if not isinstance(raw, dict):
        return prefs
    clic_raw = raw.get("clic")
    if isinstance(clic_raw, dict):
        for key in ("attendance", "class_schedule", "examinations"):
            if key in clic_raw:
                prefs["clic"][key] = bool(clic_raw[key])
    for key in ("outlook", "teams", "schedule", "fast_check"):
        if key in raw:
            prefs[key] = bool(raw[key])

    version = raw.get("version")
    is_v2 = isinstance(version, int) and version >= 2
    cal_raw = raw.get("calendar")
    invalid_target = False
    if isinstance(cal_raw, dict):
        # The calendar target and reminder profile are plain local choices; keep them across upgrades.
        if "calendar_id" in cal_raw:
            target = normalize_calendar_id(cal_raw["calendar_id"])
            if target is None:
                invalid_target = True
            else:
                prefs["calendar"]["calendar_id"] = target
        profile = normalize_reminder_profile(cal_raw.get("reminder_profile"))
        if profile is not None:
            prefs["calendar"]["reminder_profile"] = profile
        # Missing or damaged: stay unset, which keeps the calendar's own default notifications.
        prefs["calendar"]["event_reminders"] = normalize_event_reminders(cal_raw.get("event_reminders"))
    if is_v2 and isinstance(cal_raw, dict):
        for key in _CALENDAR_FLAG_KEYS:
            if key in cal_raw:
                prefs["calendar"][key] = cal_raw[key] is True
        if invalid_target:
            # A damaged target falls back to primary; never carry write consent over to that fallback.
            prefs["calendar"]["manual_write_confirmed"] = False
            prefs["calendar"]["auto_write_authorized"] = False
        if not prefs["calendar"]["manual_write_confirmed"] or not prefs["calendar"]["enabled"]:
            prefs["calendar"]["auto_write_authorized"] = False
        prefs["calendar_sync"] = bool(prefs["calendar"]["auto_write_authorized"])
    else:
        # Legacy v1 upgrade: preserve read-only choices, never treat legacy calendar_sync=true as explicit auto-write authorization.
        legacy_cal = bool(raw.get("calendar_sync", False))
        prefs["calendar"]["enabled"] = legacy_cal
        prefs["calendar"]["connected"] = False
        prefs["calendar"]["manual_write_confirmed"] = False
        prefs["calendar"]["auto_write_authorized"] = False
        prefs["calendar"]["legacy_paused"] = legacy_cal
        prefs["calendar_sync"] = False
    return prefs


def save_user_preferences(prefs):
    """Atomically save normalized v2 user-preferences.json.

    Changing calendar.calendar_id revokes manual-write confirmation and automatic-write
    authorization, so background sync never starts writing to a different calendar."""
    current = load_user_preferences()
    cal_in = prefs.get("calendar") or {}
    current_cal = current["calendar"]
    merged = {
        "version": USER_PREFERENCES_VERSION,
        "clic": {
            key: bool((prefs.get("clic") or {}).get(key, current["clic"][key]))
            for key in ("attendance", "class_schedule", "examinations")
        },
        "outlook": bool(prefs.get("outlook", current["outlook"])),
        "teams": bool(prefs.get("teams", current["teams"])),
        "schedule": bool(prefs.get("schedule", current["schedule"])),
        "fast_check": bool(prefs.get("fast_check", current["fast_check"])),
        "calendar": {
            key: bool(cal_in.get(key, current_cal[key]))
            for key in _CALENDAR_FLAG_KEYS
        },
    }
    target = normalize_calendar_id(cal_in.get("calendar_id", current_cal["calendar_id"])) or current_cal["calendar_id"]
    profile = normalize_reminder_profile(cal_in.get("reminder_profile", current_cal["reminder_profile"])) or current_cal["reminder_profile"]
    merged["calendar"]["calendar_id"] = target
    merged["calendar"]["reminder_profile"] = profile
    reminders = current_cal.get("event_reminders")
    if "event_reminders" in cal_in:
        # An explicit None clears the setting; an invalid value keeps the saved one.
        requested = cal_in["event_reminders"]
        reminders = None if requested is None else (normalize_event_reminders(requested) or reminders)
    merged["calendar"]["event_reminders"] = reminders
    if target != current_cal["calendar_id"]:
        merged["calendar"]["manual_write_confirmed"] = False
        merged["calendar"]["auto_write_authorized"] = False
    merged["calendar_sync"] = bool(merged["calendar"]["auto_write_authorized"])
    atomic_write_json(runtime_dir(create=True) / "user-preferences.json", merged, indent=2)
    return merged


def is_module_enabled(module_key, prefs=None):
    """Consistent module enablement check across setup, configure, sync, doctor, MCP, and exports."""
    p = load_user_preferences() if prefs is None else prefs
    if module_key == "ebwise":
        return True
    if module_key in {"attendance", "clic.attendance"}:
        return bool((p.get("clic") or {}).get("attendance", True))
    if module_key in {"class_schedule", "clic.class_schedule"}:
        return bool((p.get("clic") or {}).get("class_schedule", True))
    if module_key in {"examinations", "exam_timetable", "clic.examinations"}:
        return bool((p.get("clic") or {}).get("examinations", True))
    if module_key == "clic":
        return any(bool(v) for v in (p.get("clic") or {}).values())
    if module_key in {"outlook", "teams", "schedule", "fast_check"}:
        return bool(p.get(module_key, False if module_key == "fast_check" else True))
    if module_key == "calendar":
        return bool((p.get("calendar") or {}).get("enabled", False))
    if module_key in {"calendar_auto_write", "calendar.auto_write"}:
        cal = p.get("calendar") or {}
        return all(cal.get(k) is True for k in ("enabled", "manual_write_confirmed", "auto_write_authorized"))
    return False


def saved_calendar_target(prefs=None):
    """Saved Google Calendar ID ("primary" until the user configures another calendar)."""
    try:
        p = load_user_preferences() if prefs is None else prefs
    except MoodleError:
        return DEFAULT_CALENDAR_ID
    return normalize_calendar_id((p.get("calendar") or {}).get("calendar_id")) or DEFAULT_CALENDAR_ID


def saved_reminder_profile(prefs=None):
    """Saved reminder profile ("active" by default)."""
    try:
        p = load_user_preferences() if prefs is None else prefs
    except MoodleError:
        return DEFAULT_REMINDER_PROFILE
    return normalize_reminder_profile((p.get("calendar") or {}).get("reminder_profile")) or DEFAULT_REMINDER_PROFILE


def saved_event_reminders(prefs=None):
    """Saved per-event Google Calendar notifications: None (unset), "default" or a minute list."""
    try:
        p = load_user_preferences() if prefs is None else prefs
    except MoodleError:
        return None
    return normalize_event_reminders((p.get("calendar") or {}).get("event_reminders"))
