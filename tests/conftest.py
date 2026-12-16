"""Every test gets its own app data folder, so no test can read or overwrite the real
%LOCALAPPDATA%\\MMU-Academic-Agent snapshots, caches or runtime state."""
from types import SimpleNamespace

import pytest

from mmu_agent import calendar_sync, gcal_oauth_config, snapshot_store

REAL_SYSTEM_LANGUAGE = calendar_sync.system_language


@pytest.fixture(autouse=True)
def isolated_app_data(monkeypatch, tmp_path_factory):
    base = tmp_path_factory.mktemp("localappdata")
    # snapshot_store resolves the folder through the Windows shell API, which ignores the
    # LOCALAPPDATA environment variable, so both have to be redirected.
    monkeypatch.setattr(snapshot_store, "shell", SimpleNamespace(SHGetFolderPath=lambda *args: str(base)))
    monkeypatch.setenv("LOCALAPPDATA", str(base))
    # Isolate tests from any release-bundled gcal-client-secrets.json so offline `pytest -q`
    # stays 100% green on fresh Windows release ZIPs before `calendar-auth`.
    monkeypatch.setattr(gcal_oauth_config, "_bundled_config_path", lambda: base / "bundled-gcal-client-secrets.json")
    # Calendar text follows the Windows display language when unset; pin it so results do not depend on the runner.
    monkeypatch.setattr(calendar_sync, "system_language", lambda: "zh")
    for key in ("MMU_GCAL_CLIENT_ID", "MMU_GCAL_CLIENT_SECRET", "MMU_CALENDAR_PROVIDER"):
        monkeypatch.delenv(key, raising=False)
    return base
