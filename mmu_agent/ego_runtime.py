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


DEFAULT_USER_PREFERENCES = {
    "clic": {
        "attendance": True,
        "class_schedule": True,
        "examinations": True,
    },
    "outlook": True,
    "teams": True,
    "schedule": True,
    "calendar_sync": True,
}


def load_user_preferences():
    """Return user module preferences merged over all-enabled defaults."""
    prefs = {
        "clic": dict(DEFAULT_USER_PREFERENCES["clic"]),
        "outlook": DEFAULT_USER_PREFERENCES["outlook"],
        "teams": DEFAULT_USER_PREFERENCES["teams"],
        "schedule": DEFAULT_USER_PREFERENCES["schedule"],
        "calendar_sync": DEFAULT_USER_PREFERENCES["calendar_sync"],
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
    for key in ("outlook", "teams", "schedule", "calendar_sync"):
        if key in raw:
            prefs[key] = bool(raw[key])
    return prefs
