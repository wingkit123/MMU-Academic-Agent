"""Google Desktop OAuth. Only the local browser receives the consent URL."""
import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

import httpx

from .client import MoodleError
from .ego_runtime import load_user_preferences, save_user_preferences
from .gcal_oauth_config import credentials, CONFIG_HINT
from .local_fs import emit, failure
from .private_runtime import private_path, load_private, save_private

TOKEN = "gcal-oauth-token.dpapi"
ENTROPY = b"MMU Google Calendar v1"
SCOPE = "https://www.googleapis.com/auth/calendar.events"


def auth_error():
    return MoodleError("gcalendar_auth_required", r"Run .\mmu.cmd calendar-sync to connect Google Calendar.")


def load_token():
    try:
        value = load_private(TOKEN, ENTROPY)
        if (isinstance(value, dict) and isinstance(value.get("expires"), (int, float))
                and all(isinstance(value.get(k), str) and value[k] for k in ("access_token", "client_id"))):
            return value
    except (ValueError, FileNotFoundError):
        pass
    raise auth_error()


def exchange(client, secret, *, expected_refresh_token=None, **grant):
    data = {"client_id": client, **grant}
    if secret:
        data["client_secret"] = secret
    try:
        result = httpx.post("https://oauth2.googleapis.com/token", data=data, timeout=20)
        obj = result.json()
        if not isinstance(obj, dict):
            raise ValueError()
        if result.status_code == 401 or obj.get("error") in ("invalid_grant", "invalid_client"):
            raise auth_error()
        result.raise_for_status()
        if not isinstance(obj.get("access_token"), str) or not obj["access_token"]:
            raise ValueError()
        if "scope" in obj and SCOPE not in obj["scope"].split():
            raise auth_error()
        token = {"client_id": client, "client_secret": secret, "access_token": obj["access_token"],
                 "refresh_token": obj.get("refresh_token") or grant.get("refresh_token"),
                 "expires": time.time() + int(obj["expires_in"])}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise MoodleError("gcalendar_token_error", "Google token exchange failed. Check the connection and client.") from None
    if expected_refresh_token is not None:
        # Guard against a concurrent logout or re-auth finishing while the HTTP refresh was in flight.
        if not private_path(TOKEN).exists():
            raise auth_error()
        try:
            current = load_token()
        except MoodleError:
            raise auth_error() from None
        if current.get("refresh_token") != expected_refresh_token:
            raise auth_error()
    try:
        save_private(TOKEN, token, ENTROPY)
    except OSError:
        raise
    except Exception:
        raise MoodleError("gcalendar_storage_error", "Could not secure the local authorization.") from None
    return token


def access_token(force=False):
    token = load_token()
    if force or token["expires"] <= time.time() + 60:
        if not token.get("refresh_token"):
            raise auth_error()
        token = exchange(token["client_id"], token.get("client_secret"),
                         expected_refresh_token=token["refresh_token"],
                         grant_type="refresh_token", refresh_token=token["refresh_token"])
    return token["access_token"]


def _update_calendar_prefs(*, connected, revoke_writes=False):
    try:
        prefs = load_user_preferences()
        cal = dict(prefs.get("calendar") or {})
        cal["connected"] = bool(connected)
        if connected:
            cal["enabled"] = True
        if revoke_writes:
            cal["manual_write_confirmed"] = False
            cal["auto_write_authorized"] = False
            cal["legacy_paused"] = False
        prefs["calendar"] = cal
        save_user_preferences(prefs)
    except Exception as exc:
        # Sign-in itself succeeded; only the local status flag is stale, so warn instead of failing.
        print(f"Warning: could not save the Calendar connection status ({type(exc).__name__}). "
              r"Run .\mmu.cmd doctor to check it.", file=sys.stderr)


def connect(path=None, *, interactive=False):
    _, client, secret = credentials(path)
    if not client:
        raise MoodleError("gcalendar_config_missing", CONFIG_HINT)
    if interactive:
        print(
            "\nConnect Google Calendar\n\n"
            "MMU Academic Agent needs permission to\n"
            "view and edit calendar events (scope: calendar.events).\n\n"
            "Your authorization is stored locally on this PC.\n"
            "Connecting will not create any events.\n\n"
            "Tip: If Google shows \"Google hasn't verified this app\",\n"
            "click Advanced -> Go to MMU Academic Agent to continue.\n",
            file=sys.stderr,
        )
        try:
            ans = input("Open Google sign-in? [Y/n] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            raise MoodleError("gcalendar_auth_cancelled", "Google Calendar connection cancelled.") from None
        if ans not in {"", "y", "yes"}:
            raise MoodleError("gcalendar_auth_cancelled", "Google Calendar connection cancelled.")

    verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    outcome = []

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            if url.path != "/callback" or query.get("state") != [state]:
                self.send_error(400)
                return
            try:
                if "error" in query:
                    err_val = (query.get("error") or [""])[0]
                    if err_val == "access_denied":
                        raise MoodleError(
                            "gcalendar_auth_denied",
                            r"Google sign-in was denied (or the unverified app user cap / testing allowlist was reached). "
                            r"Run .\mmu.cmd calendar-sync to retry, or use .\mmu.cmd export-ics.",
                        )
                    raise auth_error()
                if len(query.get("code", [])) != 1:
                    raise auth_error()
                exchange(client, secret, grant_type="authorization_code", code=query["code"][0],
                         redirect_uri=redirect, code_verifier=verifier)
            except Exception as exc:
                outcome.append(exc)
                body = "Connection failed. Return to PowerShell."
            else:
                outcome.append(None)
                body = "Google Calendar connected! No events were written. You can close this tab and return to PowerShell."
            self.send_response(400 if outcome[0] else 200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(("<!doctype html><title>MMU Academic Agent</title>"
                              "<main style='font:20px system-ui;margin:12% auto;max-width:32em'>" + body + "</main>").encode())

    class Listener(HTTPServer):
        def get_request(self):
            sock, address = super().get_request()
            sock.settimeout(3)
            return sock, address

        def handle_error(self, *args):
            # Never print a callback request, including on a disconnected socket.
            pass

    with Listener(("127.0.0.1", 0), Callback) as server:
        redirect = f"http://127.0.0.1:{server.server_port}/callback"
        params = dict(client_id=client, redirect_uri=redirect, response_type="code", scope=SCOPE,
                      prompt="consent", access_type="offline", state=state,
                      code_challenge_method="S256", code_challenge=challenge)
        auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)
        opened = webbrowser.open(auth_url)
        if not opened:
            # Browser could not auto-open: show the copyable URL for this exact loopback session and keep waiting.
            print(
                "\nCould not open your default browser automatically.\n"
                "Copy and open this sign-in link in your browser (this window is waiting for completion):\n"
                f"  {auth_url}\n",
                file=sys.stderr,
            )
        elif interactive:
            print(
                "\nOpened Google sign-in in your default browser (waiting for completion).\n"
                "Need a different Chrome profile? Copy and open this link there instead:\n"
                f"  {auth_url}\n",
                file=sys.stderr,
            )
        server.timeout = 1
        deadline = time.monotonic() + 180
        while not outcome and time.monotonic() < deadline:
            server.handle_request()
        if not outcome:
            raise MoodleError("gcalendar_auth_timeout", "Timed out waiting for Google sign-in. Run .\\mmu.cmd calendar-sync to retry.")
        if outcome[0]:
            raise outcome[0]
    _update_calendar_prefs(connected=True, revoke_writes=True)
    return {
        "status": "connected",
        "writes_performed": 0,
        "message": "Connected — No events written.",
        "next_step": r".\mmu.cmd calendar-sync",
    }


def status(path=None):
    from .calendar_sync import _find_gcalendar
    from .gcal_provider import mode
    source = credentials(path)[0]
    try:
        _find_gcalendar()
        cli = True
    except MoodleError:
        cli = False
    stored = private_path(TOKEN).exists()
    try:
        token = load_token() if stored else {}
    except MoodleError:
        token = {}
    choice = mode()
    selected = choice if choice != "auto" else ("native" if stored else "gcalendar_cli" if cli else "none")
    return dict(status="ok", mode=choice, provider=selected, credentials_source=source,
                stored=stored, valid=token.get("expires", 0) > time.time(),
                refreshable=bool(token.get("refresh_token")), cli_available=cli)


def main(argv=None):
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--status", action="store_true")
    group.add_argument("--logout", action="store_true")
    parser.add_argument("--client-secrets-path")
    args = parser.parse_args(argv)
    try:
        if args.logout:
            private_path(TOKEN).unlink(missing_ok=True)
            _update_calendar_prefs(connected=False, revoke_writes=True)
            emit({"status": "logged_out", "auto_write_authorized": False})
        elif args.status:
            emit(status(args.client_secrets_path))
        else:
            emit(connect(args.client_secrets_path, interactive=sys.stdin.isatty() and sys.stderr.isatty()))
    except Exception as exc:
        emit(failure(exc))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
