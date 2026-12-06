import subprocess
from pathlib import Path
import pytest


@pytest.mark.parametrize("origin,success", [("https://ebwise.mmu.edu.my", False), ("http://127.0.0.1:41000", True), ("https://evil.test", False), ("http://localhost:41000", False), ("http://ebwise.mmu.edu.my", False), ("https://ebwise.mmu.edu.my:444", False), ("https://u@ebwise.mmu.edu.my", False), ("https://ebwise.mmu.edu.my/evil", False)])
def test_guarded_navigation_only_allows_fixed_origins(tmp_path, origin, success):
    module = (Path(__file__).resolve().parents[1] / "mmu_agent" / "guarded_navigation.mjs").as_uri()
    script = tmp_path / "guard.mjs"
    import json
    script.write_text('import {guardedNavigate} from ' + json.dumps(module) + ';\n' + '''
const calls=[];
const page={cdp:async(method,args)=>calls.push({method,args}),goto:async(url)=>calls.push({url}),url:async()=>ORIGIN+"/"};
try{await guardedNavigate(page,ORIGIN);console.log(JSON.stringify({ok:true,calls}))}catch(_){console.log(JSON.stringify({ok:false,calls}))}
'''.replace("ORIGIN", json.dumps(origin)), encoding="utf-8")
    result = subprocess.run(["node",str(script)], capture_output=True, text=True, timeout=10, check=True)
    data = json.loads(result.stdout)
    assert data["ok"] is success
    if success:
        assert data["calls"][1]["args"] == {"urlPatterns":[{"urlPattern":origin+"/*", "block":False}], "urls":["*"]}
    else:
        assert data["calls"] == []


def test_navigation_does_not_start_when_network_guard_fails(tmp_path):
    module = (Path(__file__).resolve().parents[1] / "mmu_agent" / "guarded_navigation.mjs").as_uri()
    script = tmp_path / "failed_guard.mjs"
    import json
    script.write_text('import {guardedNavigate} from ' + json.dumps(module) + ';\n' + '''
let navigated=false;const page={cdp:async(method)=>{if(method==="Network.setBlockedURLs")throw Error("unsupported")},goto:async()=>{navigated=true}};
try{await guardedNavigate(page,"http://127.0.0.1:41000")}catch(_){}
console.log(JSON.stringify({navigated}));
''', encoding="utf-8")
    result = subprocess.run(["node",str(script)], capture_output=True, text=True, timeout=10, check=True)
    assert json.loads(result.stdout) == {"navigated": False}


@pytest.mark.parametrize("final_url", ["http://127.0.0.1:42000/", "blob:http://127.0.0.1:41000/opaque", "http://u@127.0.0.1:41000/"])
def test_navigation_fails_if_reported_page_origin_changes(tmp_path, final_url):
    import json
    module = (Path(__file__).resolve().parents[1] / "mmu_agent" / "guarded_navigation.mjs").as_uri()
    script = tmp_path / "wrong_origin.mjs"
    script.write_text('import {guardedNavigate} from ' + json.dumps(module) + ';\n' + '''
const page={cdp:async()=>{},goto:async()=>{},url:async()=>FINAL};
try{await guardedNavigate(page,"http://127.0.0.1:41000");console.log("accepted")}catch(_){console.log("rejected")}
'''.replace("FINAL", json.dumps(final_url)), encoding="utf-8")
    result = subprocess.run(["node",str(script)], capture_output=True, text=True, timeout=10, check=True)
    assert result.stdout.strip() == "rejected"
