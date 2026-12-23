"""Read-only parser and academic signal classifier for MMU Outlook Web (OWA) messages."""
import hashlib
import re
from urllib.parse import parse_qs, urlsplit

OUTLOOK_ALLOWED_ORIGINS = (
    "https://outlook.office.com",
    "https://outlook.cloud.microsoft",
    "https://outlook.office365.com",
)
OUTLOOK_HOME_URL = "https://outlook.office.com/mail/"

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u034f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\ue000-\uf8ff]")
_SPACE_RE = re.compile(r"\s+")
_LOGIN_URL_RE = re.compile(
    r"(login\.microsoftonline\.com|login\.live\.com|login\.windows\.net|/adfs/|/oauth2/authorize)",
    re.IGNORECASE,
)
_LOGIN_TEXT_RE = re.compile(
    r"(sign in to your account|pick an account|enter password|stay signed in\?)",
    re.IGNORECASE,
)
_COURSE_CODE_RE = re.compile(r"\b[A-Z]{2,5}\d{3,5}[A-Z]?\b")
_ACADEMIC_KW_RE = re.compile(
    r"\b(ebwise|clic|mmu|assignment|deadline|due|submit|submission|quiz|test|midterm|exam|final|timetable|attendance|barring|replacement|reschedule|cancel(?:led)?|fyp|capstone|project|lecture|tutorial|lab|trimester|lecturer)\b",
    re.IGNORECASE,
)
_MEETING_URL_MAX_LEN = 2048
_MEETING_URL_BAD_CHARS_RE = re.compile(r"[\s<>\"'`\\\x00-\x1f\x7f]")
_MEETING_HOST_RE = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")
_EBWISE_PAGE_ID_RE = re.compile(r"\d{1,12}")


def normalize_meeting_url(value):
    """Return a canonical approved online-class URL (Teams, Meet, Zoom, eBwise page) or None."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw or len(raw) > _MEETING_URL_MAX_LEN or _MEETING_URL_BAD_CHARS_RE.search(raw):
        return None
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or parsed.username or parsed.password or port not in (None, 443):
        return None
    host = (parsed.hostname or "").lower()
    if not _MEETING_HOST_RE.fullmatch(host):
        return None
    path = parsed.path
    if host in {"teams.microsoft.com", "meet.google.com", "zoom.us"} or host.endswith(".zoom.us"):
        if not path or path == "/":
            return None
        return f"https://{host}{path}" + (f"?{parsed.query}" if parsed.query else "")
    if host == "ebwise.mmu.edu.my" and path == "/mod/page/view.php":
        ids = parse_qs(parsed.query, keep_blank_values=True).get("id") or []
        if len(ids) == 1 and _EBWISE_PAGE_ID_RE.fullmatch(ids[0]):
            return f"https://{host}/mod/page/view.php?id={ids[0]}"
    return None


def sanitize_text(value, *, max_len=400):
    if not isinstance(value, str):
        return ""
    cleaned = _CONTROL_RE.sub(" ", value)
    cleaned = _SPACE_RE.sub(" ", cleaned).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def is_allowed_outlook_url(url):
    if not isinstance(url, str) or not url.strip():
        return False
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        return False
    origin = f"{parsed.scheme}://{parsed.netloc.lower()}"
    return origin in OUTLOOK_ALLOWED_ORIGINS


def is_outlook_session_expired(raw):
    if not isinstance(raw, dict):
        return True
    url = str(raw.get("url") or "")
    if _LOGIN_URL_RE.search(url):
        return True
    title = str(raw.get("title") or "")
    body = str(raw.get("body_excerpt") or "")[:1000]
    if not is_allowed_outlook_url(url) and _LOGIN_TEXT_RE.search(f"{title}\n{body}"):
        return True
    return False


def classify_academic_signal(subject, sender_email, preview):
    signals = []
    sender_low = (sender_email or "").lower()
    if sender_low.endswith("@mmu.edu.my") or sender_low.endswith(".mmu.edu.my"):
        signals.append("mmu_domain")
    combined = f"{subject or ''}\n{preview or ''}"
    for code in sorted(set(_COURSE_CODE_RE.findall(combined))):
        signals.append(f"course:{code}")
    kw_hits = sorted({m.group(0).lower() for m in _ACADEMIC_KW_RE.finditer(combined)})
    for kw in kw_hits[:6]:
        signals.append(f"kw:{kw}")
    return {
        "is_academic": bool(signals),
        "academic_signals": signals[:10],
    }


def normalize_outlook_messages(raw_messages, *, max_messages=30):
    if not isinstance(raw_messages, list):
        return []
    limit = max(1, min(int(max_messages), 100))
    normalized = []
    seen_ids = set()
    for row in raw_messages:
        if len(normalized) >= limit:
            break
        if not isinstance(row, dict):
            continue
        subject = sanitize_text(row.get("subject"), max_len=240)
        sender_name = sanitize_text(row.get("sender_name"), max_len=120)
        sender_email = sanitize_text(row.get("sender_email"), max_len=160)
        received_at = sanitize_text(row.get("received_at"), max_len=64)
        preview = sanitize_text(row.get("preview"), max_len=400)
        folder = sanitize_text(row.get("folder") or "Inbox", max_len=64) or "Inbox"
        if not subject and not sender_name and not preview:
            continue
        raw_id = sanitize_text(row.get("message_id"), max_len=128)
        if not raw_id:
            digest = hashlib.sha256(
                f"{sender_name}|{sender_email}|{subject}|{received_at}".encode("utf-8")
            ).hexdigest()[:24]
            raw_id = f"owa:{digest}"
        if raw_id in seen_ids:
            continue
        seen_ids.add(raw_id)
        web_link = row.get("web_link")
        safe_link = web_link.strip() if is_allowed_outlook_url(web_link) else None
        signal = classify_academic_signal(subject, sender_email, preview)
        entry = {
            "message_id": raw_id,
            "subject": subject or "(No subject)",
            "sender_name": sender_name,
            "sender_email": sender_email,
            "received_at": received_at,
            "is_read": bool(row.get("is_read", True)),
            "folder": folder,
            "preview": preview,
            "web_link": safe_link,
            "is_academic": signal["is_academic"],
            "academic_signals": signal["academic_signals"],
            "untrusted_data": True,
        }
        meeting_url = normalize_meeting_url(row.get("meeting_url"))
        if meeting_url:
            entry["meeting_url"] = meeting_url
        normalized.append(entry)
    return normalized


def filter_outlook_messages(messages, *, unread_only=False, academic_only=False, query=None):
    items = list(messages or [])
    if unread_only:
        items = [m for m in items if not m.get("is_read", True)]
    if academic_only:
        items = [m for m in items if m.get("is_academic")]
    if isinstance(query, str) and query.strip():
        needle = query.strip().lower()
        items = [
            m for m in items
            if needle in (m.get("subject") or "").lower()
            or needle in (m.get("sender_name") or "").lower()
            or needle in (m.get("sender_email") or "").lower()
            or needle in (m.get("preview") or "").lower()
        ]
    return items
