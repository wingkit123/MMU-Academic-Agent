"""Cross-process control for the dedicated local Ego bridge."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import time
import msvcrt
from .client import MoodleError
from .local_fs import atomic_replace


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
    import json
    from tempfile import NamedTemporaryFile
    validate_designated_binding(item)
    path = runtime_dir() / "designated-space.json"
    try:
        if path.exists():
            if designated_binding() != item:
                raise MoodleError("space_mismatch", "An existing Ego Space binding conflicts with the verified Space.")
            return
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump(item, stream)
                stream.flush()
                os.fsync(stream.fileno())
                stream.close()
                atomic_replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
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
    },
}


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
    if is_v2 and isinstance(cal_raw, dict):
        for key in ("enabled", "connected", "manual_write_confirmed", "auto_write_authorized", "legacy_paused"):
            if key in cal_raw:
                prefs["calendar"][key] = cal_raw[key] is True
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
    """Atomically save normalized v2 user-preferences.json."""
    from tempfile import NamedTemporaryFile

    current = load_user_preferences()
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
            key: bool((prefs.get("calendar") or {}).get(key, current["calendar"][key]))
            for key in ("enabled", "connected", "manual_write_confirmed", "auto_write_authorized", "legacy_paused")
        },
    }
    merged["calendar_sync"] = bool(merged["calendar"]["auto_write_authorized"])
    path = runtime_dir(create=True) / "user-preferences.json"
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(merged, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            atomic_replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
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
