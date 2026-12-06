import io
import pytest
from mmu_agent import _account_pin_pipe as pipe


def test_pipe_writes_only_pin(monkeypatch):
    output = io.StringIO()
    monkeypatch.setattr(pipe, "load_pin", lambda: "42")
    monkeypatch.setattr(pipe.sys, "stdout", output)
    assert pipe.main() == 0
    assert output.getvalue() == "42"


def test_pipe_does_not_print_exception(monkeypatch):
    output = io.StringIO()
    def fail():
        raise RuntimeError("synthetic private data")
    monkeypatch.setattr(pipe, "load_pin", fail)
    monkeypatch.setattr(pipe.sys, "stdout", output)
    assert pipe.main() == 1
    assert output.getvalue() == ""
