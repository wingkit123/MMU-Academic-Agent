import json
import os
from pathlib import Path
import shutil
import subprocess
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from mmu_agent import deep_sync as ds, http_direct, snapshot_store

ROOT = Path(__file__).resolve().parents[1]


class Portal:
    def __init__(self):
        self.groups = []
        self.stamp = 123
        self.failure = None

    def call(self, function, params=None, **kwargs):
        if "classification" in (params or {}):
            return {"courses": [{"id": 1, "name": "Test"}]}
        if kwargs.get("_deep_catalog"):
            return dict(coverage="visible_active_course_catalog", forums=[dict(id=2, name="News")],
                        assignments=[dict(id=3, name="Work")], quizzes=[dict(id=4, name="Quiz")])
        request = kwargs["_deep_fetch"]
        jobs = request.get("batch", [request])
        self.groups.append(len(jobs))
        if self.failure:
            raise ds.MoodleError(self.failure, "test")
        rows = []
        for job in jobs:
            if job["op"] == "forum_discussions":
                rows.append(dict(forum_module_id=2, discussions=[
                    dict(discussion_id=i, title="Topic", modified_at=self.stamp) for i in range(5, 9)]))
            elif job["op"] == "discussion_post":
                rows.append(dict(discussion_id=job["discussionId"], modified_at=100, body_html="<p>Text</p>"))
            elif job["op"] == "assignment_detail":
                rows.append(dict(assignment_id=3))
            else:
                rows.append(dict(quiz_id=4))
        return {"items": rows} if "batch" in request else rows[0]


@pytest.fixture
def sync(monkeypatch):
    cache = {}
    monkeypatch.setenv("MMU_BROWSER_BACKEND", "cdp")
    monkeypatch.delenv("MMU_DEEP_BATCH_SIZE", raising=False)
    monkeypatch.setattr(ds, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(ds, "_acquisition_lock", nullcontext)
    monkeypatch.setattr(ds, "load_pin", lambda: 42)
    monkeypatch.setattr(ds, "_read_snapshot", lambda pin: {"paused": False})
    monkeypatch.setattr(ds, "snapshot_status", lambda *args: {"freshness": "fresh_snapshot"})
    monkeypatch.setattr(ds, "load_deep_cache", lambda pin: cache)
    monkeypatch.setattr(ds, "save_deep_cache", lambda pin, data: cache.update(data))
    return Portal(), cache


def test_incremental_batches_and_serial_equivalence(sync, monkeypatch):
    portal, cache = sync
    monkeypatch.setattr(ds, "time", SimpleNamespace(time=lambda: 500000))
    assert ds.deep_sync(backend=portal)["detail_bridge_calls"] == 3
    assert portal.groups == [3, 3, 1]
    cold = dict(cache)
    portal.groups.clear()
    assert ds.deep_sync(backend=portal)["posts_reused"] == 4
    assert portal.groups == [3]
    assert cold == cache
    monkeypatch.setenv("MMU_DEEP_BATCH_SIZE", "1")
    portal.groups.clear()
    assert ds.deep_sync(backend=portal, force_refresh_posts=True)["posts_fetched"] == 4
    assert portal.groups == [1] * 7 and cold == cache
    portal.stamp += 1
    assert ds.deep_sync(backend=portal)["posts_fetched"] == 4
    assert all(d["modified_at"] == 100 for d in cache["discussions"])
    portal.stamp = None
    assert ds.deep_sync(backend=portal)["posts_reused"] == 0
    monkeypatch.setenv("MMU_BROWSER_BACKEND", "ego")
    monkeypatch.setenv("MMU_DEEP_BATCH_SIZE", "3")
    assert ds._batch_size() == 1


@pytest.mark.parametrize("change", [dict(course_id=2), dict(forum_module_id=3), dict(listing_title="Edit"),
                                    dict(observed_at=1), dict(observed_at=9999999999), dict(body_markdown=" "),
                                    dict(listing_modified_at=None)])
def test_invalidation(sync, change):
    portal, cache = sync
    ds.deep_sync(backend=portal)
    cache["discussions"][0].update(change)
    assert ds.deep_sync(backend=portal)["posts_reused"] == 3


@pytest.mark.parametrize("error", ["rate_limited", "account_mismatch", "session_changed", "login_required"])
def test_failure_keeps_cache(sync, error):
    portal, cache = sync
    portal.failure = error
    with pytest.raises(ds.MoodleError) as exc:
        ds.deep_sync(backend=portal)
    assert exc.value.code == error and not cache and portal.groups == [3]


def test_transient_request_failed_retries_once(monkeypatch):
    monkeypatch.setattr(ds.time, "sleep", lambda _: None)
    attempts = []

    def flaky_call(*args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise ds.MoodleError("request_failed", "transient")
        return {"quiz_id": 7}

    out = ds._fetch_details(SimpleNamespace(call=flaky_call), [("quiz_detail", 7)], 1, 10)
    assert out == {("quiz_detail", 7): {"quiz_id": 7}}
    assert len(attempts) == 2

    attempts.clear()

    def always_fail(*args, **kwargs):
        attempts.append(1)
        raise ds.MoodleError("request_failed", "persistent")

    with pytest.raises(ds.MoodleError) as exc:
        ds._fetch_details(SimpleNamespace(call=always_fail), [("quiz_detail", 7)], 1, 10)
    assert exc.value.code == "request_failed"
    assert len(attempts) == 2


@pytest.mark.parametrize("reply", [{"items": []}, {"items": [{"quiz_id": 2}, {"quiz_id": 1}]}])
def test_reject_missing_or_swapped_items(reply):
    with pytest.raises(ds.MoodleError):
        ds._fetch_details(SimpleNamespace(call=lambda *a, **k: reply),
                          [("quiz_detail", 1), ("quiz_detail", 2)], 3, 10)


def test_direct_429_no_retry(monkeypatch):
    calls = []
    monkeypatch.setattr(http_direct, "extract_cdp_session", lambda *a, **k: dict(sesskey="fake", cookies=[]))
    client = SimpleNamespace(post=lambda *a, **k: calls.append(1) or SimpleNamespace(status_code=429))
    monkeypatch.setattr(http_direct, "_make_client", lambda *a, **k: nullcontext(client))
    with pytest.raises(ds.MoodleError) as exc:
        http_direct.call_moodle_ajax("https://example.invalid", "test", {}, cdp_url="test")
    assert exc.value.code == "rate_limited" and calls == [1]


def test_portal_lock_queues_only_writes(monkeypatch):
    directory = snapshot_store._private_directory()
    monkeypatch.setenv("MMU_PORTAL_GROUP", "1")
    original = snapshot_store.msvcrt.locking
    attempts = []

    def locking(fd, mode, size):
        if mode == snapshot_store.msvcrt.LK_NBLCK:
            attempts.append(mode)
            if len(attempts) == 1:
                raise OSError()
        return original(fd, mode, size)

    monkeypatch.setattr(snapshot_store.msvcrt, "locking", locking)
    with snapshot_store._write_lock(directory):
        assert len(attempts) == 2
    attempts.clear()
    with pytest.raises(ValueError, match="snapshot_busy"):
        with snapshot_store._acquisition_lock():
            pytest.fail("acquisition lock must not queue")


def test_node_batch():
    subprocess.run(["node", "tests/deep_group.mjs"], cwd=ROOT, timeout=12, check=True)


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_parallel_portals(shell, tmp_path):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip("shell missing")
    agent = tmp_path / "fake agent.ps1"
    agent.write_text(r"""
param($Action, [int]$CdpPort)
if ($CdpPort -ne 9333 -or $env:MMU_PORTAL_GROUP -ne '1') { exit 9 }
New-Item -ItemType File -Path (Join-Path $PSScriptRoot $Action) | Out-Null
$until = (Get-Date).AddSeconds(6)
while (@(Get-ChildItem $PSScriptRoot -Filter '*-sync').Count -lt 3) {
  if ((Get-Date) -gt $until) { exit 8 }
  Start-Sleep -Milliseconds 100
}
@{ name=$Action } | ConvertTo-Json -Compress
if ($Action -eq 'teams-sync') { exit 3 }
exit 0
""")
    runner = r"""
$ErrorActionPreference='Stop'
. ./scripts/portal-group.ps1
$r = Invoke-PortalGroup -Actions @('clic-sync','teams-sync','outlook-sync') -ShellPath $env:TEST_EXE -AgentPath $env:TEST_AGENT -Port 9333
$r | ConvertTo-Json -Depth 4 -Compress
"""
    result = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", runner],
                            env={**os.environ, "TEST_AGENT": str(agent), "TEST_EXE": exe},
                            cwd=ROOT, capture_output=True, timeout=25, check=True)
    data = json.loads(result.stdout)
    assert {k: v["exit_code"] for k, v in data.items()} == {"clic-sync": 0, "teams-sync": 3, "outlook-sync": 0}
    assert all(v["parsed"]["name"] == k for k, v in data.items())


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh"])
def test_portal_workflows(shell, tmp_path):
    exe = shutil.which(shell)
    if not exe:
        pytest.skip("shell missing")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ["portal-group.ps1", "scheduled-sync.ps1"]:
        shutil.copy(ROOT / "scripts" / name, scripts)
    (scripts / "agent.ps1").write_text(r"""
param($Action, [int]$CdpPort)
if ($Action -in 'refresh','deep-sync') { Write-Output '{"status":"ok"}'; exit 0 }
if ($env:MMU_PORTAL_GROUP -ne '1') { exit 5 }
if ($Action -eq 'teams-sync') { Write-Output '{"error":"teams_login_required"}'; exit 3 }
Write-Output '{"status":"ok","unread_count":5}'
exit 0
""")
    setup = (ROOT / "scripts/setup.ps1").read_text(encoding="utf-8-sig")
    stub = r"""
$ErrorActionPreference='Stop'
$agent=Join-Path $PSScriptRoot 'agent.ps1'
$psExe=$env:TEST_EXE
$CdpPort=9333
$results=@{}
$recoveryHints=New-Object System.Collections.Generic.List[string]
$useOutlook=$useTeams=$useClic=$true
"""
    stub += setup[setup.index("function Format-Elapsed"):setup.index("function Invoke-AgentStep")]
    stub += setup[setup.index("function Render-SyncBoard"):setup.index("Set-Location -LiteralPath $repo")]
    stub += setup[setup.index("$syncSteps = New-Object"):setup.index("$totalWatch.Stop()")]
    stub += """
if (($syncSteps.ExitCode -join ',') -ne '0,0,0,0,3' -or $recoveryHints.Count -ne 1) { throw 'wrong results' }
"""
    (scripts / "test-setup.ps1").write_text(stub, encoding="utf-8-sig")
    for script, args in [("test-setup.ps1", []), ("scheduled-sync.ps1", ["-IncludeOutlook", "-IncludeTeams", "-SkipCalendar"])]:
        run = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(scripts / script), *args],
                             env={**os.environ, "TEST_EXE": exe, "LOCALAPPDATA": str(tmp_path),
                                  "MMU_BROWSER_BACKEND": "cdp", "MMU_PARALLEL_PORTALS": "1"},
                             capture_output=True, timeout=40)
        assert run.returncode == 0, run.stdout + run.stderr
    log = tmp_path / "MMU-Academic-Agent/runtime/scheduled-sync.log"
    rows = {r["step"]: r for r in map(json.loads, log.read_text(encoding="utf-8-sig").splitlines())}
    assert rows["outlook-sync"]["unread_count"] == 5
    assert rows["teams-sync"]["error"] == "teams_login_required"
    assert rows["calendar-write"]["status"] == "skipped"


def test_browser_ajax_no_fallback():
    paths = [Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
             Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")]
    browser = next((path for path in paths if path.is_file()), None)
    if not browser or not (ROOT / "node_modules/playwright-core").exists():
        pytest.skip("requires local Chrome or Edge and playwright-core")
    subprocess.run(["node", "tests/deep_browser.mjs", str(browser)], cwd=ROOT, timeout=30, check=True)
