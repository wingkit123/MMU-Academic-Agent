import json
import pytest
from mmu_agent import local_verify


def test_verifier_rejects_without_approval_gate(monkeypatch):
    monkeypatch.delenv("MMU_BACKEND", raising=False)
    monkeypatch.delenv("MMU_ALLOW_REAL_DATA", raising=False)
    monkeypatch.setattr(local_verify, "EgoBackend", lambda: pytest.fail("must not instantiate"))
    with pytest.raises(SystemExit): local_verify.main()


def test_verifier_only_outputs_counts(monkeypatch, capsys):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    class Fake:
        def call(self, fn, params, refresh, _summary_only):
            assert _summary_only is True
            return {"item_count": 1}
    monkeypatch.setattr(local_verify, "EgoBackend", Fake)
    local_verify.main()
    output = capsys.readouterr().out
    assert "sensitive" not in output
    assert json.loads(output)["courses_returned"] == 1


def test_verifier_rejects_unbounded_result(monkeypatch, capsys):
    monkeypatch.setenv("MMU_BACKEND", "ego")
    monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
    class Fake:
        def call(self, fn, params, refresh, _summary_only):
            return {"item_count": 101}
    monkeypatch.setattr(local_verify, "EgoBackend", Fake)
    with pytest.raises(SystemExit) as error: local_verify.main()
    assert "invalid_response" in str(error.value)
    assert capsys.readouterr().out == ""
