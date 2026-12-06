import json
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario,expected,calls", [
    ("ok", "data", 1), ("wrong_account", "account_unverified", 0),
    ("missing_session", "account_unverified", 0), ("invalid_pin", "account_unverified", 0),
    ("account_changed", "session_changed", 1), ("key_changed", "session_changed", 1),
    ("request_failed", "request_failed", 1),
])
def test_account_guard_prototype(tmp_path, scenario, expected, calls):
    module = (Path(__file__).resolve().parents[1] / "mmu_agent" / "account_guard_prototype.mjs").as_uri()
    script = '''
import {withStableAccount} from MODULE;
const scenario=SCENARIO; let calls=0;
let state={userId:scenario==='wrong_account'?2:1,sesskey:scenario==='missing_session'?'':'synthetic_key'};
const result=await withStableAccount(scenario==='invalid_pin'?0:1,()=>state,async()=>{
  calls++;
  if(scenario==='account_changed') state.userId=2;
  if(scenario==='key_changed') state.sesskey='other_key';
  if(scenario==='request_failed') throw Error('synthetic_key');
  return {items:[]};
});
console.log(JSON.stringify({result,calls}));
'''.replace("MODULE", json.dumps(module)).replace("SCENARIO", json.dumps(scenario))
    path = tmp_path / "guard.mjs"
    path.write_text(script, encoding="utf-8")
    process = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=10, check=True)
    assert "synthetic_key" not in process.stdout + process.stderr
    payload = json.loads(process.stdout)
    assert ("data" if "data" in payload["result"] else payload["result"]["error"]) == expected
    assert payload["calls"] == calls
