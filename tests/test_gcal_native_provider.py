import base64
import hashlib
import json
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from mmu_agent import calendar_sync as sync, doctor, gcal_auth as auth, gcal_provider as provider
from mmu_agent.client import MoodleError
from mmu_agent.ego_runtime import runtime_dir
from mmu_agent.gcal_oauth_config import credentials


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    def missing():
        raise MoodleError("gcalendar_unavailable", "missing")
    monkeypatch.setattr(sync, "_find_gcalendar", missing)


def response(data, status=200):
    return httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"), json=data)


def store(expired=False):
    auth.save_private(auth.TOKEN, dict(client_id="sample", client_secret="test-secret",
        access_token="test-access", refresh_token="test-refresh", expires=time.time() + (-1 if expired else 3600)),
        auth.ENTROPY)


def test_config_priority_and_status(tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit):
        auth.main([])
    assert json.loads(capsys.readouterr().out)["error"] == "gcalendar_config_missing"
    (runtime_dir() / "gcal-client-secrets.json").write_text('{"installed":{"client_id":"local"}}')
    assert credentials()[1] == "local"
    monkeypatch.setenv("MMU_GCAL_CLIENT_ID", "env")
    assert credentials()[1] == "env"
    path = tmp_path / "example.json"
    path.write_text('{"client_id":"direct","client_secret":"test-secret"}')
    assert credentials(path) == ("explicit", "direct", "test-secret")
    store()
    assert b"test-access" not in auth.private_path(auth.TOKEN).read_bytes()
    auth.main(["--status"])
    raw = capsys.readouterr().out
    assert "test-" not in raw and json.loads(raw)["refreshable"]
    assert "connected locally" in doctor.check_gcalendar()["detail"]
    auth.main(["--logout"])
    assert not auth.status()["stored"]


def test_auto_selection(monkeypatch):
    choose = lambda: provider.select(sync._run_gcal, sync._find_gcalendar)
    assert isinstance(choose(), provider.CLI)
    with pytest.raises(MoodleError, match="missing"):
        choose().search_events("primary")
    monkeypatch.setenv("MMU_GCAL_CLIENT_ID", "sample")
    with pytest.raises(MoodleError) as exc:
        choose()
    assert exc.value.code == "gcalendar_auth_required"
    monkeypatch.setattr(sync, "_find_gcalendar", lambda: ["mock"])
    assert isinstance(choose(), provider.CLI)
    store()
    assert isinstance(choose(), provider.Native)
    monkeypatch.setenv("MMU_CALENDAR_PROVIDER", "gcalendar_cli")
    assert isinstance(choose(), provider.CLI)


def test_native_series_and_writes(monkeypatch):
    store()
    calls = []
    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        if method == "GET":
            return response({"items": [{"id": "occ", "recurringEventId": "series",
                "description": "[MMU-SYNC-KEY: class:x]"}]})
        return response({"id": "series"})
    monkeypatch.setattr(httpx, "request", request)
    existing = sync._fetch_existing_mmu_events()
    assert existing["class:x"]["id"] == "series"
    assert calls[0][2]["params"]["singleEvents"] == "false"
    ev = dict(summary="test", description="key", start="a", end="b", color="1")
    native = existing.provider
    native.create_event("a/b", ev)
    native.update_event("a/b", "series", ev)
    native.create_recurring_event("a/b", dict(ev, rrule="RRULE:FREQ=WEEKLY"))
    assert [row[0] for row in calls] == ["GET", "POST", "PATCH", "POST"]
    assert all("a%2Fb" in url and kwargs["params"] == {"sendUpdates": "none"} for _, url, kwargs in calls[1:])
    assert calls[-1][2]["json"]["recurrence"] == ["RRULE:FREQ=WEEKLY"]


@pytest.mark.parametrize("page", [{"items": [], "nextPageToken": "next"}, {"items": [{"id": "x"}] * 250}])
def test_truncated(monkeypatch, page):
    store()
    monkeypatch.setattr(httpx, "request", lambda *a, **kw: response(page))
    with pytest.raises(MoodleError) as exc:
        sync._existing_for_plan("primary", [{"sync_key": "unknown"}], {})
    assert exc.value.code == "gcalendar_search_incomplete"


def test_refresh_and_revocation(monkeypatch):
    store(expired=True)
    def refresh(url, data, timeout):
        assert data["client_secret"] == "test-secret"
        return response({"access_token": "new", "refresh_token": "rotated", "expires_in": 3600})
    monkeypatch.setattr(httpx, "post", refresh)
    assert auth.access_token() == "new" and auth.load_token()["refresh_token"] == "rotated"
    monkeypatch.setattr(httpx, "request", lambda *a, **kw: response({}, 401))
    with pytest.raises(MoodleError) as exc:
        provider.Native().search_events("primary")
    assert exc.value.code == "gcalendar_auth_required"
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: response({"error": "invalid_grant"}, 400))
    with pytest.raises(MoodleError) as exc:
        auth.access_token(force=True)
    assert exc.value.code == "gcalendar_auth_required"


def test_loopback_with_fake_browser(monkeypatch):
    monkeypatch.setenv("MMU_GCAL_CLIENT_ID", "sample")
    seen = {}
    def visit(url):
        args = parse_qs(urlsplit(url).query)
        seen.update(args)
        def browser():
            with httpx.Client(trust_env=False) as client:
                endpoint = args["redirect_uri"][0]
                seen["bad"] = client.get(endpoint, params={"code": "bad", "state": "wrong"}).status_code
                seen["ok"] = client.get(endpoint, params={"code": "good", "state": args["state"][0]}).text
        seen["thread"] = threading.Thread(target=browser)
        seen["thread"].start()
        return True
    def exchange(url, data, timeout):
        digest = hashlib.sha256(data["code_verifier"].encode()).digest()
        assert seen["code_challenge"] == [base64.urlsafe_b64encode(digest).decode().rstrip("=")]
        assert data["code"] == "good" and "client_secret" not in data
        return response({"access_token": "example", "expires_in": 300})
    monkeypatch.setattr(auth.webbrowser, "open", visit)
    monkeypatch.setattr(httpx, "post", exchange)
    auth.connect()
    seen["thread"].join(5)
    assert seen["bad"] == 400 and "connected!" in seen["ok"] and seen["scope"] == [auth.SCOPE]
