import json
import time
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, quote
import re

import httpx
import keyring

ORIGIN = "https://ebwise.mmu.edu.my"
SERVICE = "mmu-academic-agent"
ACCOUNT = "moodle-rest-token"
ALLOWED = frozenset({"core_webservice_get_site_info", "core_course_get_enrolled_courses_by_timeline_classification", "core_calendar_get_action_events_by_timesort", "core_courseformat_get_state", "mod_assign_get_assignments", "mod_forum_get_forums_by_courses", "mod_forum_get_forum_discussions", "core_course_get_contents"})

def transport_diagnostics(value):
    if not isinstance(value, dict) or value.get("stage") not in (
            "account_before", "account_after", "account_enroll", "moodle_ajax"):
        return {}
    result = {"stage": value["stage"]}
    status = value.get("http_status")
    if type(status) is int and 100 <= status <= 599:
        result["http_status"] = status
    reason = value.get("reason")
    if reason in ("page_session_changed", "profile_session_mismatch", "identity_guard_missing"):
        result["reason"] = reason
    return result


class MoodleError(Exception):
    def __init__(self, code, message, *, transport=None):
        self.code, self.message = code, message
        self.transport = transport_diagnostics(transport)
        super().__init__(message)

def clean(value, token):
    encoded = quote(token, safe="")
    def redact(text):
        text = text.replace(token, "[redacted]")
        if encoded != token:
            text = re.sub(re.escape(encoded), "[redacted]", text, flags=re.IGNORECASE)
        return text
    if isinstance(value, dict):
        return {k: clean(v, token) for k, v in value.items() if not re.search(r"sesskey|token|password|cookie|privatekey", k, re.IGNORECASE) and redact(k) == k}
    if isinstance(value, list):
        return [clean(v, token) for v in value]
    if isinstance(value, str) and value.startswith(("https://", "http://")):
        p = urlsplit(value)
        query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not re.search(r"sesskey|token|password|cookie|privatekey", k, re.IGNORECASE) and redact(k) == k])
        return redact(urlunsplit((p.scheme, p.netloc, p.path, query, p.fragment)))
    if isinstance(value, str):
        return redact(value)
    return value

class MoodleClient:
    def __init__(self, transport=None, ttl=120, token_provider=None):
        self.transport, self.ttl = transport, ttl
        self.token_provider = token_provider or self._stored_token
        self.cache = {}

    @staticmethod
    def _stored_token():
        if keyring.get_keyring().__class__.__module__ != "keyring.backends.Windows":
            raise RuntimeError("Windows Credential Manager backend required")
        return keyring.get_password(SERVICE, ACCOUNT)

    def call(self, function, params=None, *, refresh=False):
        if function not in ALLOWED:
            raise MoodleError("not_allowed", "Function is not on the read-only allowlist.")
        try:
            token = self.token_provider()
        except Exception:
            raise MoodleError("credential_store", "Cannot access the local credential store.") from None
        if not token:
            self.cache.clear()
            raise MoodleError("not_configured", "No locally stored authorized Moodle REST token.")
        params = params or {}
        # Do not reuse cached data across changes of credentials.
        import hashlib
        identity = hashlib.sha256(token.encode()).digest()
        if getattr(self, "_identity", None) != identity:
            self.cache.clear()
            self._identity = identity
        key = (function, json.dumps(params, sort_keys=True))
        now = time.monotonic()
        if not refresh and key in self.cache and now - self.cache[key][0] < self.ttl:
            return self.cache[key][1]
        data = {"wstoken": token, "wsfunction": function, "moodlewsrestformat": "json", **params}
        try:
            with httpx.Client(transport=self.transport, timeout=15, follow_redirects=False) as client:
                response = client.post(ORIGIN + "/webservice/rest/server.php", data=data)
            if response.status_code in (401, 403):
                self.cache.clear()
                raise MoodleError("authentication_or_permission", "Authentication expired or access denied; verify the token and service permissions.")
            response.raise_for_status()
            result = response.json()
        except MoodleError:
            raise
        except (httpx.HTTPError, ValueError):
            raise MoodleError("transport_error", "Moodle request failed or returned an invalid response; check connectivity and SSO/service configuration.") from None
        if isinstance(result, dict) and "exception" in result:
            code = str(result.get("errorcode", "moodle_error"))
            if code in {"invalidtoken", "accessexception", "expiredtoken", "invalidaccesstoken"}:
                self.cache.clear()
                raise MoodleError("authentication_or_permission", "Token invalid, expired, or permission denied; verify authorization.")
            raise MoodleError("moodle_error", "Moodle rejected this read request; check function availability and service permissions (code: " + ''.join(c for c in code if c.isalnum() or c in '_-')[:80] + ").")
        result = clean(result, token)
        self.cache[key] = (now, result)
        # Bound the number of entries; never write course data to disk.
        if len(self.cache) > 128:
            self.cache.pop(next(iter(self.cache)))
        return result
