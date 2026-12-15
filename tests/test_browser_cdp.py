"""Unit and Node integration tests for Chrome/Edge CDP browser backend decoupling."""
import hashlib
import json
import os
import shutil
import subprocess
import venv
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from mmu_agent import account_enroll, clic_sync, server
from mmu_agent.backends import BrowserBackend, EgoBackend
from mmu_agent.browser_runtime import (
    cdp_binding,
    resolve_browser_backend,
    resolve_cdp_url,
    store_cdp_binding,
    validate_cdp_url,
)
from mmu_agent.client import MoodleError

ROOT = Path(__file__).resolve().parents[1] / "mmu_agent"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("http://127.0.0.1:9224", "http://127.0.0.1:9224"),
        ("http://localhost:9224/", "http://localhost:9224"),
        ("http://127.0.0.1:1024", "http://127.0.0.1:1024"),
        ("http://127.0.0.1:65535", "http://127.0.0.1:65535"),
    ],
)
def test_validate_cdp_url_accepts_loopback(raw, expected):
    assert validate_cdp_url(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "https://127.0.0.1:9224",
        "http://192.168.1.10:9224",
        "http://example.com:9224",
        "http://user:pass@127.0.0.1:9224",
        "http://127.0.0.1:9224/json/version",
        "http://127.0.0.1:9224?x=1",
        "http://127.0.0.1:80",
        "http://127.0.0.1",
    ],
)
def test_validate_cdp_url_rejects_non_loopback_or_malformed(bad):
    with pytest.raises(MoodleError) as exc:
        validate_cdp_url(bad)
    assert exc.value.code == "invalid_cdp_url"


def test_resolve_browser_backend_and_cdp_url(monkeypatch):
    monkeypatch.delenv("MMU_BROWSER_BACKEND", raising=False)
    monkeypatch.delenv("MMU_CDP_URL", raising=False)
    monkeypatch.delenv("MMU_CDP_PORT", raising=False)
    assert resolve_browser_backend() == "cdp"
    assert resolve_cdp_url() == "http://127.0.0.1:9224"

    monkeypatch.setenv("MMU_CDP_PORT", "9333")
    assert resolve_cdp_url() == "http://127.0.0.1:9333"

    monkeypatch.setenv("MMU_BROWSER_BACKEND", "EGO")
    assert resolve_browser_backend() == "ego"

    monkeypatch.setenv("MMU_BROWSER_BACKEND", "firefox")
    with pytest.raises(MoodleError) as exc:
        resolve_browser_backend()
    assert exc.value.code == "invalid_configuration"


def test_store_and_load_cdp_binding(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    item = {"backend": "cdp", "cdpUrl": "http://127.0.0.1:9224/", "origin": "https://ebwise.mmu.edu.my"}
    store_cdp_binding(item)
    assert cdp_binding() == {
        "backend": "cdp",
        "cdpUrl": "http://127.0.0.1:9224",
        "origin": "https://ebwise.mmu.edu.my",
    }


def test_browser_cdp_adapter_isolation_and_fail_closed(tmp_path):
    cdp_uri = (ROOT / "browser_cdp.mjs").resolve().as_uri()
    script = tmp_path / "test_cdp_adapter.mjs"
    script.write_text(
        f"""
import {{ acquireCdpPage, validateLoopbackCdpUrl }} from {json.dumps(cdp_uri)};

let badRejected = false;
try {{ validateLoopbackCdpUrl("http://10.0.0.1:9224"); }} catch (e) {{ badRejected = e.message === "invalid_cdp_url"; }}
if (!badRejected) throw new Error("failed to reject remote CDP host");

let browserClosed = 0, contextClosed = 0, pageClosed = 0, connected = true;
let tabUrl = "https://ebwise.mmu.edu.my/my/";
let extraTab = false;
const mainPage = {{
  url: () => tabUrl,
  isClosed: () => false,
  close: async () => {{ pageClosed++; }},
  goto: async (u) => {{ tabUrl = u; }},
}};
const otherPage = {{ url: () => "https://ebwise.mmu.edu.my/course/view.php?id=1", isClosed: () => false }};
const ctx = {{
  pages: () => extraTab ? [mainPage, otherPage] : [mainPage],
  close: async () => {{ contextClosed++; }},
}};
const fakeBrowser = {{
  contexts: () => [ctx],
  isConnected: () => connected,
  close: async () => {{ browserClosed++; }},
}};

const session = await acquireCdpPage({{
  cdpUrl: "http://127.0.0.1:9224",
  origin: "https://ebwise.mmu.edu.my",
  connectOverCDP: async () => fakeBrowser,
}});
await session.verifyControl();

// Opening a second same-origin tab must fail closed with ambiguous_page
extraTab = true;
let ambigErr = null;
try {{ await session.verifyControl(); }} catch (e) {{ ambigErr = e.message; }}
if (ambigErr !== "ambiguous_page") throw new Error("expected ambiguous_page, got " + ambigErr);
extraTab = false;

// Navigating away must fail closed with session_changed
tabUrl = "https://other.example.com/";
let driftErr = null;
try {{ await session.verifyControl(); }} catch (e) {{ driftErr = e.message; }}
if (driftErr !== "session_changed") throw new Error("expected session_changed, got " + driftErr);

// Close must ONLY disconnect browser, never close user's context or page
await session.close();
if (browserClosed !== 1 || contextClosed !== 0 || pageClosed !== 0) {{
  throw new Error("unsafe close counts: " + JSON.stringify({{ browserClosed, contextClosed, pageClosed }}));
}}
console.log("CDP_ADAPTER_OK");
""",
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=15, check=True)
    assert "CDP_ADAPTER_OK" in proc.stdout


@pytest.mark.parametrize("scenario,expected", [("ok", "data"), ("mismatch", "account_mismatch"), ("enroll", "data")])
def test_bridge_cdp_mode_enforces_account_pin_and_closes_cleanly(tmp_path, scenario, expected):
    venv_dir = tmp_path / "venv"
    venv.EnvBuilder(with_pip=False).create(venv_dir)
    python = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    site = subprocess.run(
        [str(python), "-I", "-c", "import sysconfig;print(sysconfig.get_path('purelib'))"],
        text=True,
        capture_output=True,
        timeout=15,
        check=True,
    ).stdout.strip()
    package = Path(site) / "mmu_agent"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    shutil.copyfile(ROOT / "_account_pin_pipe.py", package / "_account_pin_pipe.py")
    (package / "account_identity.py").write_text("def load_pin(): return '654321'\n", encoding="utf-8")

    fake_cdp = tmp_path / "fake_cdp.mjs"
    fake_cdp.write_text(
        """
export async function acquireCdpPage({ cdpUrl, origin }) {
  globalThis.__CDP_CLOSED__ = 0;
  globalThis.__CDP_VERIFY__ = 0;
  return {
    backend: "cdp",
    cdpUrl,
    page: {
      url: () => origin + "/my/",
      evaluate: async (fn, arg) => fn(arg),
    },
    verifyControl: async () => { globalThis.__CDP_VERIFY__++; },
    close: async () => { globalThis.__CDP_CLOSED__++; },
  };
}
""",
        encoding="utf-8",
    )

    fixture = Path(__file__).with_name("ego_profile_fixture.mjs").read_text(encoding="utf-8")
    payload = {
        "browserBackend": "cdp",
        "cdpUrl": "http://127.0.0.1:9224",
        "cdpAdapterUri": fake_cdp.resolve().as_uri(),
        "function": "core_webservice_get_site_info" if scenario == "enroll" else "core_course_get_enrolled_courses_by_timeline_classification",
        "mode": "live",
        "health": scenario == "enroll",
        "origin": "https://ebwise.mmu.edu.my",
        "params": {} if scenario == "enroll" else {"classification": "all", "limit": 1, "offset": 0},
        "pinTransportUri": (ROOT / "account_pin_transport.mjs").resolve().as_uri(),
        "pythonPath": str(python),
    }
    if scenario == "enroll":
        payload["enrollmentNonce"] = "cdp-nonce-123"

    harness = (
        f"const INPUT = {json.dumps(payload)};\n"
        f"const scenario = {json.dumps(scenario)};\n"
        'globalThis.crypto ??= (await import("node:crypto")).webcrypto;\n'
        'globalThis.M = { cfg: { sesskey: "private_session" } };\n'
        'globalThis.location = new URL(INPUT.origin + "/my/");\n'
        "let fetches = 0;\n"
        "globalThis.fetch = async (url, options) => {\n"
        '  if (url === INPUT.origin + "/user/profile.php") {\n'
        '    return fakeProfileResponse({ id: scenario === "mismatch" ? 999999 : 654321, key: "private_session" });\n'
        "  }\n"
        "  fetches++;\n"
        "  return { ok: true, status: 200, json: async () => [{ error: false, data: { courses: [] } }] };\n"
        "};\n"
    )
    script = tmp_path / "cdp_bridge.mjs"
    script.write_text(
        harness
        + fixture
        + (ROOT / "ego_bridge.mjs").read_text(encoding="utf-8-sig")
        + '\nconsole.log("META:" + JSON.stringify({ fetches, closed: globalThis.__CDP_CLOSED__, verify: globalThis.__CDP_VERIFY__ }));\n',
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=20, check=True)
    assert "654321" not in proc.stdout + proc.stderr
    assert "private_session" not in proc.stdout + proc.stderr
    lines = proc.stdout.splitlines()
    result = json.loads(next(line.removeprefix("MMU_RESULT:") for line in lines if line.startswith("MMU_RESULT:")))
    meta = json.loads(next(line.removeprefix("META:") for line in lines if line.startswith("META:")))
    assert ("data" if "data" in result else result["error"]) == expected
    assert meta["closed"] == 1
    assert meta["verify"] >= 1
    if scenario == "mismatch":
        assert meta["fetches"] == 0
    if scenario == "enroll":
        assert result["data"]["proof"] == hashlib.sha256(b"cdp-nonce-123:654321").hexdigest()
        assert result["data"]["binding"] == {
            "backend": "cdp",
            "cdpUrl": "http://127.0.0.1:9224",
            "origin": "https://ebwise.mmu.edu.my",
        }


@pytest.mark.parametrize("expired", [False, True])
def test_clic_sync_mjs_cdp_mode(tmp_path, expired):
    fake_cdp = tmp_path / "fake_cdp_clic.mjs"
    fake_cdp.write_text(
        f"""
export async function acquireCdpPage({{ cdpUrl }}) {{
  globalThis.__CLIC_CLOSED__ = 0;
  globalThis.__CLIC_CLICK_OPTS__ = null;
  let currentUrl = "https://clic.mmu.edu.my/home";
  const page = {{
    url: () => currentUrl,
    goto: async (u) => {{ currentUrl = {json.dumps("https://clic.mmu.edu.my/psp/csprd/?cmd=expire") if expired else "u"}; }},
    waitForTimeout: async () => {{}},
    click: async (_sel, opts) => {{ globalThis.__CLIC_CLICK_OPTS__ = opts ?? null; }},
    evaluate: async () => ({{
      url: currentUrl,
      title: "CLIC",
      headers: ["Subject Area"],
      rows: [["CDS"]],
      body_text: {json.dumps("Your session has expired") if expired else json.dumps("Trimester 2630")},
    }}),
  }};
  return {{
    backend: "cdp",
    cdpUrl,
    page,
    verifyControl: async () => {{}},
    close: async () => {{ globalThis.__CLIC_CLOSED__++; }},
  }};
}}
""",
        encoding="utf-8",
    )
    cfg = {
        "browserBackend": "cdp",
        "cdpUrl": "http://127.0.0.1:9224",
        "cdpAdapterUri": fake_cdp.resolve().as_uri(),
        "homeUrl": "https://clic.mmu.edu.my/home",
        "urls": {
            "attendance": "https://clic.mmu.edu.my/attendance",
            "class_schedule": "https://clic.mmu.edu.my/schedule",
            "examinations": "https://clic.mmu.edu.my/exams",
        },
    }
    wrapper = tmp_path / "run_clic.mjs"
    wrapper.write_text(
        f"globalThis.__MMU_CLIC_CFG__ = {json.dumps(cfg)};\n"
        f"await import({json.dumps((ROOT / 'ego_clic_sync.mjs').resolve().as_uri())});\n"
        'console.log("META:" + JSON.stringify({ closed: globalThis.__CLIC_CLOSED__, clickOpts: globalThis.__CLIC_CLICK_OPTS__ }));\n',
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(wrapper)], capture_output=True, text=True, timeout=15, check=True)
    lines = proc.stdout.splitlines()
    result = json.loads(next(line.removeprefix("MMU_CLIC_RESULT:") for line in lines if line.startswith("MMU_CLIC_RESULT:")))
    meta = json.loads(next(line.removeprefix("META:") for line in lines if line.startswith("META:")))
    assert meta["closed"] == 1
    if expired:
        assert result["status"] == "session_expired"
    else:
        assert result["status"] == "ok"
        assert result["browser_backend"] == "cdp"
        assert meta["clickOpts"] == {"timeout": 5000}


def test_python_browser_backend_cdp_mode_and_mcp_block(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "browser")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    monkeypatch.delenv("MMU_BROWSER_BACKEND", raising=False)

    # MCP server must still block direct browser backend fail-closed
    assert server.get_courses()["error"]["code"] == "account_guard_unverified"

    # Local BrowserBackend runs node with CDP payload when HTTP direct-fetch is bypassed
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no")
    monkeypatch.setenv("MMU_HTTP_DIRECT", "0")
    seen_commands = []
    seen_payloads = []

    def fake_run(command, **kwargs):
        seen_commands.append(command)
        script_text = Path(command[1]).read_text(encoding="utf-8")
        seen_payloads.append(json.loads(script_text.splitlines()[0].removeprefix("const INPUT = ").removesuffix(";")))
        return subprocess.CompletedProcess(command, 0, 'MMU_RESULT:{"data":{"courses":[],"nextoffset":0}}\n', "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert EgoBackend is BrowserBackend
    data = BrowserBackend().call(
        "core_course_get_enrolled_courses_by_timeline_classification",
        {"classification": "all", "limit": 1, "offset": 0},
    )
    assert data == {"courses": [], "nextoffset": 0}
    assert Path(seen_commands[0][0]).name.lower().startswith("node")
    assert seen_payloads[0]["browserBackend"] == "cdp"
    assert seen_payloads[0]["cdpUrl"] == "http://127.0.0.1:9224"
    assert seen_payloads[0]["cdpAdapterUri"].endswith("browser_cdp.mjs")


def test_cdp_enrollment_stores_pin_and_cdp_binding(monkeypatch, tmp_path):
    from mmu_agent.account_identity import ACCOUNT, SERVICE

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "browser")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no")
    monkeypatch.delenv("MMU_BROWSER_BACKEND", raising=False)
    vault = {}

    class Store:
        def get_password(self, service, account):
            return vault.get((service, account))

        def set_password(self, service, account, password):
            vault[service, account] = password

    def simulate_cdp(command, **kwargs):
        script = Path(command[1]).read_text(encoding="utf-8")
        payload = json.loads(script.splitlines()[0].removeprefix("const INPUT = ").removesuffix(";"))
        proof = hashlib.sha256(f"{payload['enrollmentNonce']}:5234567".encode("ascii")).hexdigest()
        binding = {"backend": "cdp", "cdpUrl": payload["cdpUrl"], "origin": payload["origin"]}
        return subprocess.CompletedProcess(command, 0, f"MMU_RESULT:{json.dumps({'data': {'proof': proof, 'binding': binding}})}\n", "")

    monkeypatch.setattr("mmu_agent.account_identity._store", Store)
    monkeypatch.setattr(subprocess, "run", simulate_cdp)
    assert account_enroll.EgoBackend().call("core_webservice_get_site_info", _enrollment="5234567") == {
        "status": "account_pinned_and_verified",
    }
    assert vault == {(SERVICE, ACCOUNT): "5234567"}
    assert cdp_binding() == {
        "backend": "cdp",
        "cdpUrl": "http://127.0.0.1:9224",
        "origin": "https://ebwise.mmu.edu.my",
    }


def test_clic_sync_runner_dispatches_cdp_by_default(monkeypatch):
    monkeypatch.delenv("MMU_BROWSER_BACKEND", raising=False)
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        wrapper_text = Path(cmd[1]).read_text(encoding="utf-8")
        seen["cfg"] = json.loads(wrapper_text.splitlines()[0].removeprefix("globalThis.__MMU_CLIC_CFG__ = ").removesuffix(";"))
        return subprocess.CompletedProcess(cmd, 0, 'MMU_CLIC_RESULT:{"status":"ok"}\n', "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    res = clic_sync._run_ego_clic()
    assert res == {"status": "ok"}
    assert Path(seen["cmd"][0]).name.lower().startswith("node")
    assert seen["cfg"]["browserBackend"] == "cdp"
    assert seen["cfg"]["cdpUrl"] == "http://127.0.0.1:9224"
    assert seen["cfg"]["cdpAdapterUri"].endswith("browser_cdp.mjs")


def test_browser_cdp_ephemeral_open_url_closes_only_created_tab(tmp_path):
    cdp_uri = (ROOT / "browser_cdp.mjs").resolve().as_uri()
    script = tmp_path / "test_ephemeral_open.mjs"
    script.write_text(
        f"""
import {{ acquireCdpPage }} from {json.dumps(cdp_uri)};

let browserClosed = 0, ephemeralClosed = 0, existingClosed = 0;
let pages = [{{ url: () => "https://ebwise.mmu.edu.my/my/", isClosed: () => false, close: async () => {{ existingClosed++; }} }}];
const ctx = {{
  pages: () => pages,
  newPage: async () => {{
    let currentUrl = "about:blank";
    const p = {{
      url: () => currentUrl,
      isClosed: () => false,
      goto: async (u) => {{ currentUrl = u; }},
      close: async () => {{ ephemeralClosed++; pages = pages.filter((x) => x !== p); }},
    }};
    pages.push(p);
    return p;
  }},
}};
const fakeBrowser = {{
  contexts: () => [ctx],
  isConnected: () => true,
  close: async () => {{ browserClosed++; }},
}};

const session = await acquireCdpPage({{
  cdpUrl: "http://127.0.0.1:9224",
  origin: "https://teams.cloud.microsoft",
  openUrl: "https://teams.cloud.microsoft/",
  connectOverCDP: async () => fakeBrowser,
}});
if (!session.createdPage) throw new Error("expected createdPage=true");
await session.verifyControl();
await session.close();

if (ephemeralClosed !== 1 || existingClosed !== 0 || browserClosed !== 1) {{
  throw new Error("unexpected close counts: " + JSON.stringify({{ ephemeralClosed, existingClosed, browserClosed }}));
}}
console.log("EPHEMERAL_OK");
""",
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=15, check=True)
    assert "EPHEMERAL_OK" in proc.stdout


def test_clic_sync_respects_user_preferences_disable_timetable(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "snapshot")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_CLIC_FORCE_BROWSER", "1")
    runtime = tmp_path / "MMU-Academic-Agent" / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "user-preferences.json").write_text(
        json.dumps({"clic": {"attendance": True, "class_schedule": False, "examinations": True}}),
        encoding="utf-8",
    )
    seen = {}

    monkeypatch.setattr(clic_sync, "load_pin", lambda: "5234567")
    monkeypatch.setattr(clic_sync, "save_clic_cache", lambda pin, payload: seen.setdefault("saved", payload))

    def fake_runner(**kwargs):
        seen["sections"] = kwargs.get("sections")
        return {
            "status": "ok",
            "attendance": {"url": "https://clic.mmu.edu.my/att", "headers": [], "rows": [], "body_text": ""},
            "examinations": {"url": "https://clic.mmu.edu.my/exm", "headers": [], "rows": [], "body_text": ""},
        }

    monkeypatch.setattr(clic_sync, "_run_ego_clic", fake_runner)
    res = clic_sync.sync_clic()
    assert res["status"] == "ok"
    assert seen["sections"] == {"attendance": True, "class_schedule": False, "examinations": True}
    assert res["class_schedule_count"] == 0


def test_http_direct_moodle_ajax_uses_cached_session_and_retries_on_invalidsesskey(monkeypatch, tmp_path):
    from mmu_agent import http_direct

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    http_direct._MEM_CACHE.clear()

    probes = []
    def fake_probe(cdp_url, origin, *, extract_sesskey=False, timeout=15):
        probes.append(extract_sesskey)
        return {
            "status": "ok",
            "cookies": [{"name": "MoodleSession", "value": f"sess-{len(probes)}"}],
            "sesskey": f"key-{len(probes)}",
            "userid": 5234567,
        }

    monkeypatch.setattr(http_direct, "_probe_cdp_via_node", fake_probe)

    posts = []
    class FakeResp:
        def __init__(self, status_code, data):
            self.status_code = status_code
            self._data = data
        def json(self):
            return self._data

    class FakeClient:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, params=None, headers=None, json=None, follow_redirects=None):
            assert follow_redirects is False
            posts.append((params["sesskey"], json[0]["methodname"]))
            if len(posts) == 1:
                return FakeResp(200, [{"error": True, "exception": {"errorcode": "invalidsesskey", "message": "expired"}}])
            if json[0]["methodname"] == "core_courseformat_get_state":
                state = {"course": {"id": 101}, "cm": [{"id": 7, "name": "Lab 1", "module": "assign", "visible": True, "uservisible": True, "sectionnumber": 1}]}
                return FakeResp(200, [{"error": False, "data": json_mod.dumps(state)}])
            return FakeResp(200, [{"error": False, "data": {"courses": [{"id": 101}]}}])

    json_mod = json
    monkeypatch.setattr(http_direct, "_make_client", lambda cookies, timeout=15.0: FakeClient())
    data = http_direct.call_moodle_ajax(
        "https://ebwise.mmu.edu.my",
        "core_course_get_enrolled_courses_by_timeline_classification",
        {"classification": "all", "limit": 1, "offset": 0},
        cdp_url="http://127.0.0.1:9224",
        expected_user_id="5234567",
    )
    assert data == {"courses": [{"id": 101}]}
    assert len(probes) == 2
    assert posts == [
        ("key-1", "core_course_get_enrolled_courses_by_timeline_classification"),
        ("key-2", "core_course_get_enrolled_courses_by_timeline_classification"),
    ]

    state_data = http_direct.call_moodle_ajax(
        "https://ebwise.mmu.edu.my",
        "core_courseformat_get_state",
        {"courseid": 101},
        cdp_url="http://127.0.0.1:9224",
        expected_user_id="5234567",
    )
    assert state_data["assignments"] == [{"id": 7, "name": "Lab 1", "module": "assign", "sectionnumber": 1}]
    assert state_data["coverage"] == "visible_course_module_metadata_only"
