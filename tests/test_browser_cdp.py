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


@pytest.mark.parametrize("filename", ["ego_metadata_probe_v2.mjs", "ego_metadata_probe.mjs"])
def test_metadata_probes_v1_and_v2_support_cdp(tmp_path, filename):
    fake_cdp = tmp_path / "fake_cdp_probe.mjs"
    fake_cdp.write_text(
        """
export async function acquireCdpPage({ cdpUrl, origin }) {
  globalThis.__PROBE_CLOSED__ = 0;
  return {
    backend: "cdp",
    cdpUrl,
    page: {
      url: () => origin + "/my/",
      evaluate: async (fn, arg) => fn(arg),
    },
    verifyControl: async () => {},
    close: async () => { globalThis.__PROBE_CLOSED__++; },
  };
}
""",
        encoding="utf-8",
    )
    payload = {
        "browserBackend": "cdp",
        "cdpUrl": "http://127.0.0.1:9224",
        "cdpAdapterUri": fake_cdp.resolve().as_uri(),
        "mode": "synthetic",
        "origin": "http://127.0.0.1:18765",
        "maxCourses": 1,
    }
    harness = (
        f"const INPUT = {json.dumps(payload)};\n"
        'globalThis.M = { cfg: { userId: 1, sesskey: "k" } };\n'
        'globalThis.location = new URL(INPUT.origin + "/my/");\n'
        "globalThis.fetch = async (_url, opts) => {\n"
        "  const method = JSON.parse(opts.body)[0].methodname;\n"
        '  const data = method === "core_courseformat_get_state"\n'
        '    ? JSON.stringify({ course: { id: 10 }, cm: [{ id: 1, module: "assign", visible: true, uservisible: true }, { id: 2, module: "resource", visible: true, uservisible: true }] })\n'
        "    : { courses: [{ id: 10 }] };\n"
        "  return { ok: true, status: 200, json: async () => [{ error: false, data }] };\n"
        "};\n"
    )
    script = tmp_path / f"run_{filename}"
    script.write_text(
        harness
        + (ROOT / filename).read_text(encoding="utf-8-sig")
        + '\nconsole.log("CLOSED:" + globalThis.__PROBE_CLOSED__);\n',
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=15, check=True)
    lines = proc.stdout.splitlines()
    result = json.loads(next(line.removeprefix("MMU_METADATA:") for line in lines if line.startswith("MMU_METADATA:")))
    assert result == {
        "status": "ok",
        "courses_sampled": 1,
        "assignments": 1,
        "resources": 1,
        "coverage": "visible_module_metadata_only",
    }
    assert "CLOSED:1" in lines


def test_python_browser_backend_cdp_mode_and_mcp_block(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MMU_BACKEND", "browser")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
    monkeypatch.delenv("MMU_BROWSER_BACKEND", raising=False)

    # MCP server must still block direct browser backend fail-closed
    assert server.get_courses()["error"]["code"] == "account_guard_unverified"

    # Local BrowserBackend runs node with CDP payload without needing Ego designated-space.json
    monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no")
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
