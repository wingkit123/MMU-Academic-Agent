"""Passive CLiC sign-in state from the dedicated browser's local tab list.

Reads only the loopback Chrome/Edge debugging endpoint (``/json/list``) and the local module
preferences. It never contacts CLiC, navigates, opens or launches a browser, syncs, or reads
cookies or credentials. A tab counts as CLiC only when its URL is ``https://clic.mmu.edu.my``
exactly (default port, no user info); it counts as expired only when that URL is the
explicit PeopleSoft expiry/sign-in URL recognised by ``clic_parser.is_clic_session_expired``.

Output is one state and nothing else (no URLs, titles or page content):
  expired      a CLiC tab shows the expired-session / sign-in URL
  not_expired  CLiC tab(s) open and none shows that URL (not proof of a valid session)
  absent       no CLiC tab open
  disabled     every CLiC module is turned off in preferences
  unknown      the endpoint or preferences could not be read
"""
import argparse
import json
import os
import urllib.request
from urllib.parse import urlsplit

from .browser_runtime import validate_cdp_url
from .clic_parser import CLIC_ORIGIN, is_clic_session_expired
from .local_fs import emit

STATES = ("expired", "not_expired", "absent", "disabled", "unknown")
_CLIC_HOST = urlsplit(CLIC_ORIGIN).hostname
_MAX_LIST_BYTES = 2_000_000


def is_clic_tab_url(url):
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == "https" and parts.hostname == _CLIC_HOST and port in (None, 443)
            and not parts.username and not parts.password)


def classify_targets(targets, *, clic_enabled=True):
    """Classify a ``/json/list`` payload. Pure function: no I/O."""
    if not clic_enabled:
        return "disabled"
    if not isinstance(targets, list):
        return "unknown"
    found = expired = False
    for target in targets:
        if not isinstance(target, dict) or target.get("type") != "page":
            continue
        url = target.get("url")
        if not is_clic_tab_url(url):
            continue
        found = True
        if is_clic_session_expired(url, ""):
            expired = True
    if expired:
        return "expired"
    return "not_expired" if found else "absent"


def _clic_enabled():
    try:
        from .ego_runtime import is_module_enabled, load_user_preferences
        return is_module_enabled("clic", load_user_preferences())
    except Exception:
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect, so a loopback endpoint cannot bounce the probe to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _build_opener():
    # No proxy and no redirects: the request must stay on the loopback debugging endpoint.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _list_targets(endpoint, timeout):
    opener = _build_opener()
    with opener.open(f"{endpoint}/json/list", timeout=timeout) as response:
        if response.status != 200:
            raise ValueError("cdp_list_unavailable")
        raw = response.read(_MAX_LIST_BYTES + 1)
    if len(raw) > _MAX_LIST_BYTES:
        raise ValueError("cdp_list_too_large")
    return json.loads(raw.decode("utf-8"))


def probe(cdp_url="http://127.0.0.1:9224", *, timeout=1.5, list_targets=None):
    enabled = _clic_enabled()
    if enabled is None:
        return "unknown"
    if not enabled:
        return "disabled"
    try:
        endpoint = validate_cdp_url(cdp_url)
        targets = (list_targets or _list_targets)(endpoint, timeout)
    except Exception:
        return "unknown"
    return classify_targets(targets, clic_enabled=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cdp-url", default=os.environ.get("MMU_CDP_URL") or "http://127.0.0.1:9224")
    args = parser.parse_args(argv)
    emit({"status": "ok", "clic_tab_state": probe(args.cdp_url)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
