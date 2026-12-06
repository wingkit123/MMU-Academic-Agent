import json
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario,expected,calls", [
    ("ok", "data", 1), ("no_identity", "account_unverified", 0),
    ("account_during_fetch", "account_mismatch", 1),
    ("key_during_fetch", "session_changed", 1),
    ("account_during_body", "account_mismatch", 1),
    ("key_during_body", "session_changed", 1),
    ("change_before_retry", "moodle_error", 1),
    ("takeover", "user_control", 1),
    ("duplicate_id", "space_mismatch", 1),
    ("page_changed", "space_mismatch", 1),
    ("target_changed", "space_mismatch", 1),
    ("takeover_in_pre_tabs", "user_control", 0),
    ("takeover_in_post_tabs", "user_control", 1),
])
def test_bridge_discards_changed_session(tmp_path, scenario, expected, calls):
    bridge = (Path(__file__).resolve().parents[1] / "mmu_agent" / "ego_bridge.mjs").read_text(encoding="utf-8-sig")
    start = bridge.index("  let expectedUserId = null;")
    end = bridge.index("  let task, page, liveProfileId;", start)
    bridge = bridge[:start] + "  let expectedUserId = 5;\n" + bridge[end:]
    harness = r'''
const scenario=SCENARIO;
const INPUT={profileId:"p",function:"core_course_get_enrolled_courses_by_timeline_classification",health:false,mode:"live",origin:"https://ebwise.mmu.edu.my",space:"MMU Academic Agent",params:{classification:"all",limit:1,offset:0}};
globalThis.M={cfg:{sesskey:'private_key'}};
globalThis.location={origin:INPUT.origin,protocol:'https:'};
let calls=0, ownership='agent', checks=0, account=scenario==='no_identity'?0:5;
globalThis.fetch=async(url)=>{
  if (url === INPUT.origin + "/user/profile.php") return fakeProfileResponse({id:account,key:M.cfg.sesskey});
  calls++;
  if(scenario==='takeover') ownership='agentDelegatedToUser';
  if(scenario==='account_during_fetch') account=6;
  if(scenario==='key_during_fetch') M.cfg.sesskey='changed_key';
  if(scenario==='change_before_retry') {setTimeout(()=>{account=6},0);return {status:503,ok:false}}
  return {status:200,ok:true,json:async()=>{
    if(scenario==='account_during_body') account=6;
    if(scenario==='key_during_body') M.cfg.sesskey='changed_key';
    return [{error:false,data:{courses:[]}}];
  }};
};
const page={label:'page1',targetId:'target1',url:async()=>INPUT.origin+'/my',evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:1,ownership:'agent',pages:async()=>[page],tabs:async()=>{if(scenario==='takeover_in_pre_tabs' && calls===0 || scenario==='takeover_in_post_tabs' && calls===1) ownership='agentDelegatedToUser';return [{url:INPUT.origin+'/my',targetId:scenario==='target_changed' && calls?'target2':'target1',label:scenario==='page_changed' && calls?'page2':'page1'}]}};
const profiles=async()=>[{name:'MMU Academic',id:'p'}];
const ego={listTaskSpaces:async()=>{checks++;return {taskSpaces:[{id:1,name:INPUT.space,profileId:'p',createdBy:'agent',ownership},...(scenario==='duplicate_id' && calls?[{id:1,name:'other',profileId:'p',createdBy:'agent',ownership}]:[])]}}};
const taskSpace=async()=>task;
'''.replace("SCENARIO", json.dumps(scenario))
    path = tmp_path / "bridge.mjs"
    fixture = Path(__file__).with_name("ego_profile_fixture.mjs").read_text(encoding="utf-8")
    path.write_text(harness + fixture + bridge + '\nconsole.log("CALLS:"+calls);', encoding="utf-8")
    process = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=10, check=True)
    assert "private_key" not in process.stdout + process.stderr
    lines = process.stdout.splitlines()
    result = json.loads(next(line.removeprefix("MMU_RESULT:") for line in lines if line.startswith("MMU_RESULT:")))
    assert ("data" if "data" in result else result["error"]) == expected
    assert f"CALLS:{calls}" in lines
