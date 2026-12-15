"""Every test gets its own app data folder, so no test can read or overwrite the real
%LOCALAPPDATA%\\MMU-Academic-Agent snapshots, caches or runtime state."""
from types import SimpleNamespace

import pytest

from mmu_agent import gcal_oauth_config, snapshot_store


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
    for key in ("MMU_GCAL_CLIENT_ID", "MMU_GCAL_CLIENT_SECRET", "MMU_CALENDAR_PROVIDER"):
        monkeypatch.delenv(key, raising=False)
    return base
