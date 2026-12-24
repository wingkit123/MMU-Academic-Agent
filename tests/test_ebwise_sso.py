import json
import shutil
import subprocess
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from mmu_agent import ebwise_sso


def test_parse_result_accepts_only_a_known_state():
    assert ebwise_sso.parse_result('noise\nMMU_EBWISE_SSO:{"state":"signed_in"}') == "signed_in"
    assert ebwise_sso.parse_result('MMU_EBWISE_SSO:{"state":"unknown"}') == "sso_failed"
    assert ebwise_sso.parse_result("no result") == "sso_failed"


def test_attempt_passes_pinned_account_and_requires_zero_exit(monkeypatch):
    monkeypatch.setattr(ebwise_sso, "node_executable", lambda: "node")
    monkeypatch.setattr(ebwise_sso, "browser_lock", nullcontext)
    monkeypatch.setattr(ebwise_sso, "load_pin", lambda: 42)
    seen = []

    def runner(executable, script, cfg_global, config, *, timeout):
        seen.append((executable, config, timeout))
        return SimpleNamespace(returncode=0, stdout='MMU_EBWISE_SSO:{"state":"signed_in"}')

    state = ebwise_sso.attempt(runner=runner, listener_check=lambda endpoint: True)
    assert state == "signed_in"
    assert seen[0][1]["expectedUserId"] == 42

    def failed_runner(*args, **kwargs):
        return SimpleNamespace(returncode=1, stdout='MMU_EBWISE_SSO:{"state":"signed_in"}')

    assert ebwise_sso.attempt(runner=failed_runner, listener_check=lambda endpoint: True) == "sso_failed"


def test_attempt_fails_closed_when_listener_is_not_the_dedicated_browser(monkeypatch):
    monkeypatch.setattr(ebwise_sso, "node_executable", lambda: "node")
    monkeypatch.setattr(ebwise_sso, "browser_lock", nullcontext)
    monkeypatch.setattr(ebwise_sso, "load_pin", lambda: 42)
    called = []

    state = ebwise_sso.attempt(
        runner=lambda *a, **k: called.append(True),
        listener_check=lambda endpoint: False,
    )
    assert state == "cdp_unavailable"
    assert called == []


NODE = shutil.which("node")
requires_node = pytest.mark.skipif(not NODE, reason="Node.js not available")


@requires_node
@pytest.mark.parametrize("scenario,expected", [
    ("user_action", "user_action_required"),
    ("oidc_in_progress", "user_action_pending"),
    ("other_microsoft_tab", "ambiguous_tabs"),
    ("account_mismatch", "account_mismatch"),
])
def test_mjs_sso_keeps_other_accounts_and_microsoft_pages_untouched(scenario, expected):
    script = r'''
import { runSso, LOGIN_URL, SSO_URL } from "./mmu_agent/ebwise_sso.mjs";
const scenario = process.env.FAKE_SSO_SCENARIO;
globalThis.fetch = async () => new Response(JSON.stringify({
  webSocketDebuggerUrl: "ws://127.0.0.1:9224/devtools/browser/fake"
}), { status: 200 });
let pages = [];
let clickCount = 0;
let gotoCount = 0;
let broughtFront = false;
let closed = false;
const ctx = {
  pages: () => pages,
  newPage: async () => { throw new Error("unexpected page creation"); },
};
function makePage(url) {
  const page = {
    currentUrl: url,
    url() { return this.currentUrl; },
    context: () => ctx,
    isClosed: () => false,
    bringToFront: async () => { broughtFront = true; },
    waitForLoadState: async () => {},
  };
  page.goto = async () => { gotoCount++; page.currentUrl = LOGIN_URL; };
  page.locator = () => ({ nth: () => ({
    getAttribute: async name => name === "href" ? SSO_URL : "_self",
    click: async () => {
      clickCount++;
      page.currentUrl = "https://login.microsoftonline.com/common/oauth2/authorize?redirect_uri=" +
        encodeURIComponent("https://ebwise.mmu.edu.my/auth/oidc/");
    },
  }) });
  return page;
}
if (scenario === "user_action") pages = [makePage(LOGIN_URL)];
if (scenario === "oidc_in_progress") pages = [makePage(SSO_URL)];
if (scenario === "other_microsoft_tab") pages = [makePage("https://login.microsoftonline.com/common/oauth2/authorize?redirect_uri=https%3A%2F%2Foutlook.office.com%2F")];
if (scenario === "account_mismatch") pages = [makePage("https://ebwise.mmu.edu.my/my/")];
const browser = { contexts: () => [ctx], close: async () => { closed = true; } };
const result = await runSso({
  cdpUrl: "http://127.0.0.1:9224",
  expectedUserId: 42,
  connectOverCDP: async () => browser,
  verify: async () => "account_mismatch",
  findLink: async () => 0,
  waitMs: 25,
  pollMs: 5,
  navTimeoutMs: 10,
});
console.log(JSON.stringify({ state: result.state, clickCount, gotoCount, broughtFront, closed }));
'''
    import os

    env = {**os.environ, "FAKE_SSO_SCENARIO": scenario}
    result = subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=ebwise_sso._SCRIPT.parents[1],
        env=env,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["state"] == expected
    if scenario == "user_action":
        assert payload["clickCount"] == 1 and payload["broughtFront"] is True
    else:
        assert payload["clickCount"] == 0 and payload["gotoCount"] == 0
    assert payload["closed"] is True
