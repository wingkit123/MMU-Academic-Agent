"""Central read-only feedback links for MMU Academic Agent.

Links are passive navigation targets only: the app never submits feedback automatically.
Paste your public Google Form URL into ``FEEDBACK_FORM_URL`` once created.
"""
from urllib.parse import urlsplit

GITHUB_ISSUES_URL = "https://github.com/wingkit123/MMU-Academic-Agent/issues/new/choose"
FEEDBACK_FORM_URL = "https://forms.gle/JXTtbiwBb6zJVbfc9"


def _safe_https_url(url: str) -> str | None:
    text = (url or "").strip()
    if not text:
        return None
    parts = urlsplit(text)
    if parts.scheme != "https" or not parts.netloc:
        return None
    return text


def feedback_links() -> list[tuple[str, str]]:
    """Return ``(key, https_url)`` pairs for UI footers (``form`` first when configured)."""
    links: list[tuple[str, str]] = []
    form_url = _safe_https_url(FEEDBACK_FORM_URL)
    if form_url:
        links.append(("feedback_form", form_url))
    issues_url = _safe_https_url(GITHUB_ISSUES_URL)
    if issues_url:
        links.append(("feedback_github", issues_url))
    return links
