"""Read-only parser and academic signal classifier for MMU Microsoft Teams Web updates."""
import hashlib
import re
from urllib.parse import urlsplit

TEAMS_ALLOWED_ORIGINS = (
    "https://teams.cloud.microsoft",
    "https://teams.microsoft.com",
)
TEAMS_HOME_URL = "https://teams.cloud.microsoft/"
VALID_TEAMS_KINDS = ("channel_post", "assignment", "meeting")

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
_COURSE_CODE_RE = re.compile(r"(?<![A-Z0-9])[A-Z]{2,4}\d{4}(?![A-Z0-9])")
_ACADEMIC_KW_RE = re.compile(
    r"\b(ebwise|clic|mmu|announcement|assignment|deadline|due|submit|submission|quiz|test|midterm|exam|final|timetable|attendance|replacement|reschedule|cancel(?:led)?|fyp|capstone|project|lecture|tutorial|lab|trimester|class|meeting|recording)\b",
    re.IGNORECASE,
)


def sanitize_text(value, *, max_len=400):
    if not isinstance(value, str):
        return ""
    cleaned = _CONTROL_RE.sub(" ", value)
    cleaned = _SPACE_RE.sub(" ", cleaned).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def is_allowed_teams_url(url):
    if not isinstance(url, str) or not url.strip():
        return False
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        return False
    origin = f"{parsed.scheme}://{parsed.netloc.lower()}"
    return origin in TEAMS_ALLOWED_ORIGINS


def is_teams_session_expired(raw):
    if not isinstance(raw, dict):
        return True
    url = str(raw.get("url") or "")
    if _LOGIN_URL_RE.search(url):
        return True
    title = str(raw.get("title") or "")
    body = str(raw.get("body_excerpt") or "")[:1000]
    if not is_allowed_teams_url(url) and _LOGIN_TEXT_RE.search(f"{title}\n{body}"):
        return True
    return False


def classify_teams_signal(kind, team_name, channel_name, title, preview):
    signals = []
    if kind in ("assignment", "meeting"):
        signals.append(f"kind:{kind}")
    combined = f"{team_name or ''}\n{channel_name or ''}\n{title or ''}\n{preview or ''}"
    for code in sorted(set(_COURSE_CODE_RE.findall(combined))):
        signals.append(f"course:{code}")
    kw_hits = sorted({m.group(0).lower() for m in _ACADEMIC_KW_RE.finditer(combined)})
    for kw in kw_hits[:6]:
        signals.append(f"kw:{kw}")
    return {
        "is_academic": bool(signals),
        "academic_signals": signals[:10],
    }


def normalize_teams_items(raw_items, *, max_items=30):
    if not isinstance(raw_items, list):
        return []
    limit = max(1, min(int(max_items), 100))
    normalized = []
    seen_ids = set()
    for row in raw_items:
        if len(normalized) >= limit:
            break
        if not isinstance(row, dict):
            continue
        raw_kind = str(row.get("kind") or "channel_post").strip().lower()
        kind = raw_kind if raw_kind in VALID_TEAMS_KINDS else "channel_post"
        team_name = sanitize_text(row.get("team_name"), max_len=140)
        channel_name = sanitize_text(row.get("channel_name"), max_len=120)
        author = sanitize_text(row.get("author"), max_len=120)
        title = sanitize_text(row.get("title"), max_len=240)
        timestamp = sanitize_text(row.get("timestamp"), max_len=64)
        due_at = sanitize_text(row.get("due_at"), max_len=64)
        preview = sanitize_text(row.get("preview"), max_len=400)
        if not title and not preview:
            continue
        raw_id = sanitize_text(row.get("item_id"), max_len=128)
        if not raw_id:
            digest = hashlib.sha256(
                f"{kind}|{team_name}|{channel_name}|{author}|{title}|{timestamp}|{due_at}".encode("utf-8")
            ).hexdigest()[:24]
            raw_id = f"teams:{digest}"
        if raw_id in seen_ids:
            continue
        seen_ids.add(raw_id)
        web_link = row.get("web_link")
        safe_link = web_link.strip() if is_allowed_teams_url(web_link) else None
        signal = classify_teams_signal(kind, team_name, channel_name, title, preview)
        normalized.append({
            "item_id": raw_id,
            "kind": kind,
            "team_name": team_name,
            "channel_name": channel_name,
            "author": author,
            "title": title or preview[:120],
            "timestamp": timestamp,
            "due_at": due_at,
            "preview": preview,
            "web_link": safe_link,
            "is_academic": signal["is_academic"],
            "academic_signals": signal["academic_signals"],
            "untrusted_data": True,
        })
    return normalized


def merge_teams_items(existing_items, new_items, *, max_items=150):
    limit = max(1, min(int(max_items), 300))
    merged = []
    seen_ids = set()
    for source in (new_items or (), existing_items or ()):
        for item in source:
            if len(merged) >= limit:
                return merged
            if not isinstance(item, dict):
                continue
            item_id = item.get("item_id")
            if not isinstance(item_id, str) or not item_id or item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            merged.append(item)
    return merged


def filter_teams_items(items, *, kind=None, academic_only=False, team_query=None, query=None):
    rows = list(items or [])
    if isinstance(kind, str) and kind.strip():
        target = kind.strip().lower()
        rows = [item for item in rows if (item.get("kind") or "").lower() == target]
    if academic_only:
        rows = [item for item in rows if item.get("is_academic")]
    if isinstance(team_query, str) and team_query.strip():
        t_needle = team_query.strip().lower()
        rows = [
            item for item in rows
            if t_needle in (item.get("team_name") or "").lower()
            or t_needle in (item.get("channel_name") or "").lower()
        ]
    if isinstance(query, str) and query.strip():
        needle = query.strip().lower()
        rows = [
            item for item in rows
            if needle in (item.get("title") or "").lower()
            or needle in (item.get("team_name") or "").lower()
            or needle in (item.get("channel_name") or "").lower()
            or needle in (item.get("author") or "").lower()
            or needle in (item.get("preview") or "").lower()
        ]
    return rows
