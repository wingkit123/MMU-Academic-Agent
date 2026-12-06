"""Local account identity helpers; never expose identifiers to MCP clients."""
import re
import keyring
from .client import MoodleError, SERVICE

ACCOUNT = "ego-ebwise-mmu-edu-my-user-id"
MAX_SAFE_ID = 9007199254740991


def canonical_user_id(value):
    if type(value) is int:
        number = value
    elif isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,15}", value):
        number = int(value)
        if str(number) != value: raise ValueError("Invalid account identifier")
    else:
        raise ValueError("Invalid account identifier")
    if not 1 <= number <= MAX_SAFE_ID: raise ValueError("Invalid account identifier")
    return str(number)


def _store():
    try:
        backend = keyring.get_keyring()
        if backend.__class__.__module__ != "keyring.backends.Windows": raise ValueError()
        return backend
    except Exception:
        raise MoodleError("credential_store", "Windows Credential Manager is required.") from None


def load_pin():
    backend = _store()
    try:
        value = backend.get_password(SERVICE, ACCOUNT)
        if value is None: raise MoodleError("account_not_pinned", "The Moodle account identity has not been confirmed locally.")
        return canonical_user_id(value)
    except MoodleError:
        raise
    except Exception:
        raise MoodleError("credential_store", "The local account identity could not be verified.") from None


def save_pin(value, *, user_confirmed=False):
    if user_confirmed is not True:
        raise MoodleError("confirmation_required", "Confirm the signed-in Moodle account locally before pinning it.")
    try: identity = canonical_user_id(value)
    except ValueError: raise MoodleError("invalid_account", "The Moodle account identity is invalid.") from None
    from .ego_runtime import browser_lock
    with browser_lock():
        save_verified_pin_locked(identity)
    return {"status":"account_pinned"}


def save_verified_pin_locked(identity):
    """Persist a verified identity while the caller holds browser_lock."""
    try:
        identity = canonical_user_id(identity)
        backend = _store()
        current = backend.get_password(SERVICE, ACCOUNT)
        if current is not None and canonical_user_id(current) != identity:
            raise MoodleError("account_mismatch", "The entered account does not match the locally pinned account.")
        if current is None:
            backend.set_password(SERVICE, ACCOUNT, identity)
        if load_pin() != identity:
            raise MoodleError("credential_store", "The account pin could not be verified after storage.")
    except MoodleError:
        raise
    except Exception:
        raise MoodleError("credential_store", "The local account identity could not be stored.") from None
