import json
import threading
import urllib.request
from urllib.parse import parse_qs, urlsplit

import pytest

from mmu_agent import calendar_sync, ego_runtime, gcal_auth
from mmu_agent.client import MoodleError


def test_gcal_connect_interactive_decline_opens_no_browser(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(gcal_auth, "credentials", lambda path=None: ("local", "cid-1", "sec-1"))
    opened = []
    monkeypatch.setattr(gcal_auth.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr("builtins.input", lambda _p="": "n")

    with pytest.raises(MoodleError) as exc:
        gcal_auth.connect(interactive=True)
    assert exc.value.code == "gcalendar_auth_cancelled"
    assert opened == []


def test_gcal_connect_prints_copyable_url_when_browser_cannot_open_and_writes_zero_events(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(gcal_auth, "credentials", lambda path=None: ("local", "cid-1", "sec-1"))
    monkeypatch.setattr(gcal_auth, "exchange", lambda *a, **kw: {"access_token": "tok"})

    def fake_open(url):
        # Simulate browser failing to auto-open; user copies printed URL and completes loopback callback.
        parsed = urlsplit(url)
        qs = parse_qs(parsed.query)
        cb = f"{qs['redirect_uri'][0]}?code=abc123&state={qs['state'][0]}"
        threading.Timer(0.1, lambda: urllib.request.urlopen(cb, timeout=5).read()).start()
        return False

    monkeypatch.setattr(gcal_auth.webbrowser, "open", fake_open)
    result = gcal_auth.connect(interactive=False)
    captured = capsys.readouterr()
    assert result["status"] == "connected"
    assert result["writes_performed"] == 0
    assert "https://accounts.google.com/o/oauth2/v2/auth?" in captured.err

    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["connected"] is True
    assert prefs["calendar"]["auto_write_authorized"] is False
    assert prefs["calendar_sync"] is False


def test_gcal_connect_access_denied_reports_specific_error(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(gcal_auth, "credentials", lambda path=None: ("local", "cid-1", "sec-1"))

    def fake_open(url):
        qs = parse_qs(urlsplit(url).query)
        cb = f"{qs['redirect_uri'][0]}?error=access_denied&state={qs['state'][0]}"
        def hit():
            try:
                urllib.request.urlopen(cb, timeout=5).read()
            except Exception:
                pass
        threading.Timer(0.1, hit).start()
        return True

    monkeypatch.setattr(gcal_auth.webbrowser, "open", fake_open)
    with pytest.raises(MoodleError) as exc:
        gcal_auth.connect(interactive=False)
    assert exc.value.code == "gcalendar_auth_denied"


def test_gcal_logout_revokes_auto_write_authorization(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    ego_runtime.save_user_preferences({
        "calendar": {"enabled": True, "connected": True, "manual_write_confirmed": True, "auto_write_authorized": True},
    })
    token_file = tmp_path / "tok.dpapi"
    token_file.write_bytes(b"secret")
    monkeypatch.setattr(gcal_auth, "private_path", lambda name: token_file)

    gcal_auth.main(["--logout"])
    assert not token_file.exists()
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["connected"] is False
    assert prefs["calendar"]["auto_write_authorized"] is False
    assert prefs["calendar_sync"] is False


def test_scheduled_calendar_sync_blocks_without_explicit_auto_write_authorization(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_SCHEDULED_RUN", "1")

    # Even with legacy v1 calendar_sync=true, scheduled write must be blocked!
    runtime = tmp_path / "MMU-Academic-Agent" / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "user-preferences.json").write_text(json.dumps({"calendar_sync": True}), encoding="utf-8")

    monkeypatch.setattr(calendar_sync, "load_pin", lambda: "12345")
    monkeypatch.setattr(calendar_sync, "collect_deadlines", lambda pin, now=None: ([], {"discussions": []}, {}))
    monkeypatch.setattr(calendar_sync, "extract_announcement_notices", lambda d: {"week1_monday": None, "notices": [], "undated": []})
    monkeypatch.setattr(calendar_sync, "load_syllabus_notices", lambda pin, week1_monday=None, snapshot=None: ([], []))
    monkeypatch.setattr(calendar_sync, "build_calendar_plan", lambda items, notices=None, now=None: [])

    with pytest.raises(calendar_sync.CalendarWriteBlocked) as exc:
        calendar_sync.sync_to_google_calendar(dry_run=False)
    assert exc.value.payload["reason"] == "calendar_auto_write_not_authorized"
    assert exc.value.payload["writes_performed"] == 0


def test_interactive_calendar_sync_preview_confirm_and_separate_auto_write_prompt(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    calls = []

    def fake_sync(*, calendar_id="primary", dry_run=False, now=None, expected_preview_hash=None):
        calls.append(dry_run)
        if dry_run:
            return {
                "status": "dry_run",
                "planned_events": 3,
                "remote_comparison": {"status": "ok", "would_create": 2, "would_update": 1, "would_skip": 0},
            }
        return {"status": "ok", "created_count": 2, "updated_count": 1, "skipped_count": 0}

    monkeypatch.setattr(calendar_sync, "sync_to_google_calendar", fake_sync)

    # First try: decline apply -> zero writes
    monkeypatch.setattr("builtins.input", lambda _p="": "n")
    res_cancel = calendar_sync._interactive_calendar_sync("primary")
    assert res_cancel["status"] == "cancelled"
    assert calls == [True]

    # Second try: accept apply ("y"), then accept future auto-write ("y")
    answers = iter(["y", "y"])
    monkeypatch.setattr("builtins.input", lambda _p="": next(answers))
    res_ok = calendar_sync._interactive_calendar_sync("primary")
    assert res_ok["status"] == "ok"
    assert res_ok["auto_write_authorized"] is True
    assert calls == [True, True, False]
    prefs = ego_runtime.load_user_preferences()
    assert prefs["calendar"]["manual_write_confirmed"] is True
    assert prefs["calendar"]["auto_write_authorized"] is True


def test_gcal_oauth_config_bundled_fallback_and_priority(monkeypatch, tmp_path):
    from mmu_agent import gcal_oauth_config

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.delenv("MMU_GCAL_CLIENT_ID", raising=False)
    monkeypatch.delenv("MMU_GCAL_CLIENT_SECRET", raising=False)

    bundled_file = tmp_path / "release" / "gcal-client-secrets.json"
    bundled_file.parent.mkdir(parents=True)
    bundled_file.write_text(
        json.dumps({"installed": {"client_id": "bundled-id", "client_secret": "bundled-sec"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(gcal_oauth_config, "_bundled_config_path", lambda: bundled_file)

    assert gcal_oauth_config.credentials() == ("bundled", "bundled-id", "bundled-sec")

    # Local runtime file overrides bundled
    local_dir = ego_runtime.runtime_dir(create=True)
    (local_dir / "gcal-client-secrets.json").write_text(
        json.dumps({"installed": {"client_id": "local-id", "client_secret": "local-sec"}}),
        encoding="utf-8",
    )
    assert gcal_oauth_config.credentials() == ("local", "local-id", "local-sec")

    # Env overrides local
    monkeypatch.setenv("MMU_GCAL_CLIENT_ID", "env-id")
    monkeypatch.setenv("MMU_GCAL_CLIENT_SECRET", "env-sec")
    assert gcal_oauth_config.credentials() == ("environment", "env-id", "env-sec")

    # Explicit path overrides all
    explicit = tmp_path / "explicit.json"
    explicit.write_text(json.dumps({"client_id": "exp-id", "client_secret": "exp-sec"}), encoding="utf-8")
    assert gcal_oauth_config.credentials(explicit) == ("explicit", "exp-id", "exp-sec")


def test_build_release_zip_bundles_gcal_and_excludes_git(tmp_path):
    import hashlib
    import subprocess
    import zipfile
    from pathlib import Path

    repo = Path(__file__).resolve().parent.parent
    script = repo / "scripts" / "build-release-zip.ps1"
    out_dir = tmp_path / "out"

    proc = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-Version",
            "v0.0.0-test",
            "-OutDir",
            str(out_dir),
            "-GcalClientId",
            "test-release-client-id",
            "-GcalClientSecret",
            "test-release-client-secret",
            "-RequireGcalOAuth",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    meta = json.loads(proc.stdout.strip())
    assert meta["status"] == "ok"
    assert meta["gcal_oauth_bundled"] is True

    zip_path = Path(meta["zip_path"])
    assert zip_path.is_file()
    actual_sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    assert meta["sha256"] == actual_sha
    assert actual_sha in Path(meta["sha256_path"]).read_text(encoding="utf-8")

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        assert any(n.endswith("gcal-client-secrets.json") for n in names)
        assert any(n.endswith("bootstrap.cmd") for n in names)
        assert not any("/.git/" in n or n.startswith(".git/") or "/.venv/" in n for n in names)
        bundled_raw = zf.read("MMU-Academic-Agent/gcal-client-secrets.json").decode("utf-8")
        bundled_json = json.loads(bundled_raw)
        assert bundled_json["installed"]["client_id"] == "test-release-client-id"
        assert bundled_json["installed"]["client_secret"] == "test-release-client-secret"
