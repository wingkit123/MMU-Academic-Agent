import io

import pytest

from mmu_agent import account_enroll


@pytest.fixture(autouse=True)
def no_live_detection(monkeypatch):
    monkeypatch.setattr(account_enroll, "detect_user_id", lambda: None)


def test_existing_pin_failure_reports_only_allowlisted_diagnostics(monkeypatch, capsys):
    from mmu_agent.client import MoodleError
    monkeypatch.setattr(account_enroll, "load_pin", lambda: "123456")
    def fail(*args, **kwargs):
        raise MoodleError("session_changed", "private", transport={"stage": "account_enroll", "reason": "profile_session_mismatch", "secret": "private"})
    monkeypatch.setattr(account_enroll.EgoBackend, "call", fail)
    assert account_enroll.main(["--verify-existing"]) == 1
    captured = capsys.readouterr()
    assert '"reason": "profile_session_mismatch"' in captured.err
    assert "private" not in captured.err and "123456" not in captured.err


@pytest.mark.parametrize("case,success", [
    ("ok", True), ("noninteractive", False), ("invalid", False),
    ("not_confirmed", False), ("env_missing", False), ("cancelled", False),
])
def test_enrollment_is_visible_confirmed_and_fail_closed(monkeypatch, capsys, case, success):
    monkeypatch.setattr(account_enroll.sys.stdin, "isatty", lambda: case != "noninteractive")
    monkeypatch.setattr(account_enroll.sys.stderr, "isatty", lambda: True)
    if case != "env_missing":
        monkeypatch.setenv("MMU_BACKEND", "browser")
        monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    else:
        monkeypatch.delenv("MMU_BACKEND", raising=False)
    prompts = []
    answers = iter(["invalid" if case == "invalid" else "7654321", "NO" if case == "not_confirmed" else "YES"])
    def visible(prompt):
        prompts.append(prompt)
        if case == "cancelled":
            raise EOFError
        return next(answers)
    monkeypatch.setattr("builtins.input", visible)
    stored = []
    def verify(self, method, *, _enrollment):
        stored.append((method, _enrollment))
        return {"status": "account_pinned_and_verified"}
    monkeypatch.setattr(account_enroll.EgoBackend, "call", verify)
    assert (account_enroll.main([]) == 0) is success
    assert stored == ([("core_webservice_get_site_info", "7654321")] if success else [])
    captured = capsys.readouterr()
    # The ID is typed visibly but never echoed back in output or errors.
    assert "7654321" not in captured.out + captured.err
    if case in {"env_missing", "noninteractive"}:
        assert prompts == []  # fail before asking for the ID
    if case == "ok":
        assert "Participants" in captured.err and "Forum" not in captured.err


def test_enrollment_reads_one_identity_from_stdin_without_echo(monkeypatch, capsys):
    monkeypatch.setattr(account_enroll.sys, "stdin", io.StringIO("5234567\n"))
    def verify(self, method, *, _enrollment):
        assert method == "core_webservice_get_site_info"
        assert _enrollment == "5234567"
        return {"status": "account_pinned_and_verified"}
    monkeypatch.setattr(account_enroll.EgoBackend, "call", verify)
    assert account_enroll.main(["--verified-stdin"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "account_pinned_and_verified\n"
    assert captured.err == ""


@pytest.mark.parametrize("matches", [True, False])
def test_noninteractive_enrollment_only_stores_matching_browser_proof(monkeypatch, tmp_path, matches):
    import hashlib
    import json
    import subprocess
    from pathlib import Path
    from urllib.parse import unquote, urlsplit

    from mmu_agent.account_identity import ACCOUNT, SERVICE
    from mmu_agent.client import MoodleError
    from mmu_agent.ego_runtime import DESIGNATED_BINDING, designated_binding

    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no")
    monkeypatch.setenv("MMU_EGO_TARGET", "dedicated")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    vault = {}

    class Store:
        def get_password(self, service, account):
            return vault.get((service, account))

        def set_password(self, service, account, password):
            vault[service, account] = password

    binding = DESIGNATED_BINDING

    def simulate_browser(command, **kwargs):
        uri = json.loads(command[-1].removeprefix("await import(").removesuffix(")"))
        script = Path(unquote(urlsplit(uri).path).lstrip("/")).read_text(encoding="utf-8")
        assert "5234567" not in script + " ".join(command)
        payload = json.loads(script.splitlines()[0].removeprefix("const INPUT = ").removesuffix(";"))
        seen = "5234567" if matches else "5234568"
        proof = hashlib.sha256(f"{payload['enrollmentNonce']}:{seen}".encode("ascii")).hexdigest()
        result = {"data": {"proof": proof, "binding": binding}}
        return subprocess.CompletedProcess(command, 0, f"MMU_RESULT:{json.dumps(result)}\n", "")

    monkeypatch.setattr("mmu_agent.account_identity._store", Store)
    monkeypatch.setattr(subprocess, "run", simulate_browser)
    backend = account_enroll.EgoBackend()
    if matches:
        assert backend.call("core_webservice_get_site_info", _enrollment="5234567") == {
            "status": "account_pinned_and_verified",
        }
        assert vault == {(SERVICE, ACCOUNT): "5234567"}
        assert designated_binding() == binding
    else:
        with pytest.raises(MoodleError) as error:
            backend.call("core_webservice_get_site_info", _enrollment="5234567")
        assert error.value.code == "account_mismatch"
        assert not vault


@pytest.mark.parametrize("answer,expected", [("", "108717"), ("n", "7654321")])
def test_detected_id_is_accepted_or_overridden(monkeypatch, answer, expected):
    monkeypatch.setattr(account_enroll.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(account_enroll.sys.stderr, "isatty", lambda: True)
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setattr(account_enroll, "detect_user_id", lambda: "108717")
    answers = iter([answer, "7654321", "YES"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    stored = []
    monkeypatch.setattr(account_enroll.EgoBackend, "call", lambda self, m, *, _enrollment: stored.append(_enrollment) or {"status": "account_pinned_and_verified"})
    assert account_enroll.main([]) == 0
    assert stored == [expected]


def test_detect_user_id_returns_none_on_failure(monkeypatch):
    from mmu_agent.client import MoodleError
    monkeypatch.undo()
    monkeypatch.setattr(account_enroll, "resolve_cdp_url", lambda: "http://127.0.0.1:9224")
    def boom(*a, **k):
        raise MoodleError("login_required", "x")
    monkeypatch.setattr(account_enroll, "extract_cdp_session", boom)
    assert account_enroll.detect_user_id() is None