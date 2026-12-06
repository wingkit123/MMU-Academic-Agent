import json
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario,accepted", [
    ("ok", True), ("empty", False), ("zero", False), ("leading_zero", False),
    ("unsafe", False), ("newline", False), ("oversized", False), ("failed", False),
    ("signal", False), ("timeout", False), ("throw", False),
])
def test_account_transport_rejects_bad_child_results(tmp_path, scenario, accepted):
    module = (Path(__file__).resolve().parents[1] / "mmu_agent" / "account_pin_transport.mjs").as_uri()
    script = '''
import {readAccountPin} from MODULE;
const scenario=SCENARIO;
const values={ok:'42',empty:'',zero:'0',leading_zero:'042',unsafe:'9007199254740992',newline:'42\\n',oversized:'1'.repeat(1025)};
function spawn(path,args,options) {
  if(path!==process.execPath || JSON.stringify(args)!=='["-I","-m","mmu_agent._account_pin_pipe"]' || options.shell!==false || options.windowsHide!==true || options.timeout!==3000 || options.maxBuffer!==1024 || JSON.stringify(options.stdio)!=='["ignore","pipe","pipe"]') throw Error('bad options');
  if(scenario==='throw') throw Error('synthetic private');
  return {status:scenario==='failed'?1:0, signal:scenario==='signal'?'SIGTERM':null, error:scenario==='timeout'?Error('synthetic private'):null, stdout:values[scenario]??'42',stderr:'synthetic private'};
}
try { const id=readAccountPin(spawn,process.execPath); console.log(JSON.stringify({ok:id===42})); }
catch(e) { console.log(JSON.stringify({ok:false,error:e.message})); }
'''.replace("MODULE", json.dumps(module)).replace("SCENARIO", json.dumps(scenario))
    path = tmp_path / "transport.mjs"
    path.write_text(script, encoding="utf-8")
    result = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=10, check=True)
    assert "synthetic private" not in result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is accepted
    if not accepted:
        assert payload["error"] == "account_unavailable"


@pytest.mark.parametrize("runner", ["node", "ego"])
def test_actual_isolated_python_helper_pipe(tmp_path, runner):
    if runner == "ego" and os.getenv("MMU_RUN_EGO_CLI_TESTS") != "1":
        pytest.skip("requires installed Ego CLI")
    venv_dir = tmp_path / "synthetic-venv"
    venv.EnvBuilder(with_pip=False).create(venv_dir)
    python = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    site = subprocess.run([str(python), "-I", "-c", "import sysconfig;print(sysconfig.get_path('purelib'))"], capture_output=True, text=True, timeout=15, check=True).stdout.strip()
    package = Path(site) / "mmu_agent"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    original = Path(__file__).resolve().parents[1] / "mmu_agent"
    shutil.copyfile(original / "_account_pin_pipe.py", package / "_account_pin_pipe.py")
    (package / "account_identity.py").write_text("def load_pin(): return '7654321'\n", encoding="utf-8")
    module = (original / "account_pin_transport.mjs").as_uri()
    script = '''
import {spawnSync} from 'node:child_process';
import {readAccountPin} from MODULE;
try { const id=readAccountPin(spawnSync,PYTHON); console.log('PIPE_RESULT:'+(id===7654321)); }
catch (_) { console.log('PIPE_RESULT:false'); }
'''.replace("MODULE", json.dumps(module)).replace("PYTHON", json.dumps(str(python)))
    path = tmp_path / "pipe-check.mjs"
    path.write_text(script, encoding="utf-8")
    command = ["node", str(path)] if runner == "node" else ["ego-browser", "nodejs", "-e", "await import(" + json.dumps(path.as_uri()) + ")"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=True)
    output = result.stdout + "\n" + result.stderr
    assert "PIPE_RESULT:true" in output
    assert "7654321" not in output
    (package / "account_identity.py").write_text("def load_pin(): raise RuntimeError('synthetic private error')\n", encoding="utf-8")
    failed = subprocess.run(command, capture_output=True, text=True, timeout=20, check=True)
    output = failed.stdout + "\n" + failed.stderr
    assert "PIPE_RESULT:false" in output
    assert "synthetic private error" not in output
