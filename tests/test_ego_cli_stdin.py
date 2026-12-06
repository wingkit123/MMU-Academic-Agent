"""Optional transport characterization; this does not establish confidentiality."""
import os
import shutil
import subprocess

import pytest


@pytest.mark.skipif(os.getenv("MMU_RUN_EGO_CLI_TESTS") != "1", reason="requires installed Ego CLI")
def test_ego_cli_stdin_modes():
    executable = shutil.which("ego-browser")
    assert executable is not None
    marker = "417853"
    code = f"const pin = '{marker}'; console.log('MMU_PIPE_TEST:' + (pin === '{marker}'));"
    piped = subprocess.run([executable, "nodejs"], input=code, capture_output=True, text=True, timeout=15, check=True)
    output = piped.stdout + "\n" + piped.stderr
    assert "MMU_PIPE_TEST:true" in output
    assert marker not in output

    code = "let s=''; for await (const c of process.stdin) s+=c; console.log('MMU_STDIN_LENGTH:'+s.length)"
    evaluated = subprocess.run([executable, "nodejs", "-e", code], input=marker, capture_output=True, text=True, timeout=15, check=True)
    assert "MMU_STDIN_LENGTH:0" in evaluated.stdout + "\n" + evaluated.stderr


@pytest.mark.skipif(os.getenv("MMU_RUN_EGO_CLI_TESTS") != "1", reason="requires installed Ego CLI")
def test_ego_cli_can_receive_synthetic_child_output_without_echo():
    executable = shutil.which("ego-browser")
    assert executable is not None
    script = "const {spawnSync}=await import('node:child_process');const p=spawnSync('node',['-e',\"process.stdout.write('local-synthetic-marker')\"],{encoding:'utf8'});console.log('MMU_CHILD_TEST:'+(p.status===0&&p.stdout==='local-synthetic-marker'));"
    result = subprocess.run([executable, "nodejs", "-e", script], capture_output=True, text=True, timeout=15, check=True)
    output = result.stdout + "\n" + result.stderr
    assert "MMU_CHILD_TEST:true" in output
    assert "local-synthetic-marker" not in output
