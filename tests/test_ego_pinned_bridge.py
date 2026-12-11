import json
import os
import shutil
import subprocess
import venv
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario,expected,calls", [
    ("ok", "data", 1), ("mismatch", "account_mismatch", 0), ("missing_pin", "account_unavailable", 0),
    ("missing_flag", "invalid_response", 1), ("login_expired", "login_required", 1),
    ("inconsistent", "account_unverified", 0), ("duplicate", "account_unverified", 0),
    ("other_profile", "account_unverified", 0), ("user_owned", "user_control", 0),
    ("enroll", "data", 0), ("profile_key_mismatch", "session_changed", 0), ("card_hidden", "data", 2), ("card_oversize", "data", 2),
    ("forum_metadata", "data", 1),
    ("course_only", "data", 1), ("course_only_mismatch", "account_mismatch", 0),
    ("course_conflict", "account_unverified", 0), ("malformed_course", "account_unverified", 0), ("no_identity_links", "account_unverified", 0),
])
def test_bridge_loads_pin_before_moodle_fetch(tmp_path, scenario, expected, calls):
    root = Path(__file__).resolve().parents[1] / "mmu_agent"
    venv_dir = tmp_path / "venv"
    venv.EnvBuilder(with_pip=False).create(venv_dir)
    python = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    site = subprocess.run([str(python), "-I", "-c", "import sysconfig;print(sysconfig.get_path('purelib'))"], text=True, capture_output=True, timeout=15, check=True).stdout.strip()
    package = Path(site) / "mmu_agent"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    shutil.copyfile(root / "_account_pin_pipe.py", package / "_account_pin_pipe.py")
    fake = "def load_pin(): raise RuntimeError('private_failure')\n" if scenario == "missing_pin" else "def load_pin(): return '654321'\n"
    (package / "account_identity.py").write_text(fake, encoding="utf-8")
    harness = r'''
const scenario=SCENARIO;
const INPUT={profileId:'p',function:'core_course_get_enrolled_courses_by_timeline_classification',mode:'live',origin:'https://ebwise.mmu.edu.my',space:'MMU Academic Agent',params:{classification:'all',limit:1,offset:0},pinTransportUri:TRANSPORT,pythonPath:PYTHON};
if (scenario === 'enroll') {
  INPUT.enrollmentNonce = 'fixture-nonce';
  INPUT.profileId = null;
  INPUT.function = 'core_webservice_get_site_info';
  INPUT.health = true;
  globalThis.crypto ??= (await import("node:crypto")).webcrypto;
}
if (scenario.startsWith('card_')) {
  INPUT.function = 'core_courseformat_get_state';
  INPUT.params = {courseid:7};
  INPUT.summaryOnly = true;
  INPUT.assignmentId = 9;
}
if (scenario === 'forum_metadata') {
  INPUT.function = 'core_courseformat_get_state'; INPUT.params = {courseid:7}; INPUT.forumMetadata = true;
}
globalThis.M={cfg:{sesskey:'private_session'}};
globalThis.location=new URL(INPUT.origin+'/my'); let fetches=0;
globalThis.fetch=async(url, options)=>{
  if (url === INPUT.origin + "/user/profile.php") {
    if (options.redirect !== "manual" || options.credentials !== "same-origin") throw Error("unsafe profile request");
    const id = ['mismatch', 'course_only_mismatch'].includes(scenario) ? 765432 : 654321;
    const courseOnly = ['course_only', 'course_only_mismatch', 'no_identity_links'].includes(scenario);
    return fakeProfileResponse({id, otherId:scenario==='inconsistent'?765432:id, forum:!courseOnly,
      courseIds:scenario==='no_identity_links'?[]:courseOnly?[id, id]:scenario==='course_conflict'?[765432]:[id],
      key:scenario==='profile_key_mismatch'?'other_private_session':'private_session', duplicate:scenario==='duplicate', malformedCourse:scenario==='malformed_course',
      url:scenario==='other_profile'?url+'?id=765432':url});
  }
  fetches++;
  if (scenario === 'forum_metadata') {
    const cm = [{id:9,visible:true,uservisible:true,module:'forum',name:'Visible forum',sectionnumber:0},
                {id:10,visible:true,uservisible:false,module:'forum',name:'Hidden forum',sectionnumber:0}];
    return {ok:true,status:200,json:async()=>[{error:false,data:JSON.stringify({course:{id:7},cm})}]};
  }
  if (scenario.startsWith('card_')) {
    if (url.searchParams.get('info') === 'core_courseformat_get_state') {
      const cm = [{id:9, visible:true, uservisible:true, module:'assign', name:'Fixture', sectionnumber:0}];
      return {ok:true,status:200,json:async()=>[{error:false,data:JSON.stringify({course:{id:7},cm})}]};
    }
    if (scenario === 'card_oversize') return new Response(JSON.stringify([{error:false,data:'x'.repeat(3100000)}]));
    let removed = false;
    const anchor = {style:{display:'none'}, attributes:[], closest:()=>null, remove:()=>{removed=true;},
      textContent:'Hidden brief', getAttribute:()=>'/pluginfile.php/1/mod_assign/introattachment/0/hidden.pdf'};
    const region = {attributes:[], closest:()=>null,
      querySelectorAll:selector=>!removed && ['*','a[href]'].includes(selector)?[anchor]:[],
      get textContent(){return removed?'Visible':'Visible Hidden brief';},
      get outerHTML(){return '<div>'+this.textContent+'</div>';}};
    const description = {...region, cloneNode:()=>region};
    const hiddenDescription = {...description, style:{display:'none'}};
    const root = {querySelector:selector=>selector==='.activity-altcontent'?hiddenDescription:null,
      querySelectorAll:()=>[hiddenDescription, description]};
    globalThis.document = {createElement:()=>({content:{querySelectorAll:()=>[root]}})};
    return new Response(JSON.stringify([{error:false,data:'<div>Fixture</div>'}]));
  }
  return {ok:true,status:200,json:async()=>scenario==='missing_flag'?[{data:{courses:[]}}]:scenario==='login_expired'?[{error:true,exception:{errorcode:'servicerequireslogin'}}]:[{error:false,data:{courses:[]}}]};
};
const page={label:'page1',targetId:'target1',url:async()=>INPUT.origin+'/my',evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:1,ownership:'agent',pages:async()=>[page],tabs:async()=>[{label:'page1',targetId:'target1',url:INPUT.origin+'/my'}]};
const profiles=async()=>[{name:'MMU Academic',id:'p'}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:1,name:INPUT.space,profileId:'p',createdBy:scenario==='user_owned'?'user':'agent',ownership:scenario==='user_owned'?'user':'agent'}]})};
const taskSpace=async()=>{if (scenario==='user_owned') throw Error("must not attach"); return task;};
'''.replace("SCENARIO",json.dumps(scenario)).replace("TRANSPORT",json.dumps((root / "account_pin_transport.mjs").as_uri())).replace("PYTHON",json.dumps(str(python)))
    script = tmp_path / "bridge.mjs"
    fixture = Path(__file__).with_name("ego_profile_fixture.mjs").read_text(encoding="utf-8")
    script.write_text(harness + fixture + (root / "ego_bridge.mjs").read_text(encoding="utf-8-sig") + '\nconsole.log("FETCHES:"+fetches);', encoding="utf-8")
    proc = subprocess.run(["node",str(script)],capture_output=True,text=True,timeout=20,check=True)
    assert all(secret not in proc.stdout + proc.stderr for secret in ("654321", "765432", "private_session", "private_failure"))
    lines=proc.stdout.splitlines()
    result=json.loads(next(line.removeprefix("MMU_RESULT:") for line in lines if line.startswith("MMU_RESULT:")))
    assert ("data" if "data" in result else result["error"]) == expected
    assert f"FETCHES:{calls}" in lines
    if scenario == "card_hidden":
        assert result["data"]["attachment_links_observed"] == 0
        assert result["data"]["fragment"] == "<div>Visible</div>"
        assert result["data"]["description_status"] == "observed"
    if scenario == "card_oversize":
        assert result["data"]["status"] == "response_over_limit"
        assert "fragment" not in result["data"]
    if scenario == "login_expired":
        assert result["transport"] == {"stage": "moodle_ajax", "http_status": 200}
    if scenario == "mismatch":
        assert result["transport"] == {"stage": "account_before"}
    if scenario == "profile_key_mismatch":
        assert result["transport"] == {"stage": "account_before", "reason": "profile_session_mismatch"}
    if scenario == "enroll":
        import hashlib
        assert result["data"] == {
            "proof": hashlib.sha256(b"fixture-nonce:654321").hexdigest(),
            "binding": {"id": 1, "profileId": "p", "name": "MMU Academic Agent"},
        }
    if scenario == "forum_metadata":
        assert result["data"] == {"forums": [{"id": 9, "name": "Visible forum"}], "complete": False,
                                  "coverage": "visible_forum_metadata_only"}


@pytest.mark.parametrize("mismatch", [False, True])
def test_probe_checks_pin_without_returning_account_id(tmp_path, mismatch):
    root = Path(__file__).resolve().parents[1] / "mmu_agent"
    venv_dir = tmp_path / "venv"
    venv.EnvBuilder(with_pip=False).create(venv_dir)
    python = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    site = subprocess.run([str(python), "-I", "-c", "import sysconfig;print(sysconfig.get_path('purelib'))"], text=True, capture_output=True, timeout=15, check=True).stdout.strip()
    package = Path(site) / "mmu_agent"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    shutil.copyfile(root / "_account_pin_pipe.py", package / "_account_pin_pipe.py")
    (package / "account_identity.py").write_text("def load_pin(): return '654321'\n", encoding="utf-8")
    harness = r'''
const INPUT={profileId:'p',mode:'dedicated',origin:'https://ebwise.mmu.edu.my',space:'MMU Academic Agent',maxCourses:1,pinTransportUri:TRANSPORT,pythonPath:PYTHON};
globalThis.M={cfg:{userId:MISMATCH?765432:654321,sesskey:'private_session'}};
globalThis.location={origin:INPUT.origin,protocol:'https:'}; let fetches=0;
globalThis.fetch=async()=>{fetches++;return {ok:true,status:200,json:async()=>[{error:false,data:{courses:[]}}]}};
let identityExposed=false;
const page={label:'page1',targetId:'target1',url:async()=>INPUT.origin+'/my',evaluate:async(fn,arg)=>{const result=await fn(arg);identityExposed||=Object.hasOwn(result,'userId');return result}};
const task={spaceId:1,ownership:'agent',pages:async()=>[page],tabs:async()=>[{label:'page1',targetId:'target1',url:INPUT.origin+'/my'}]};
const profiles=async()=>[{name:'MMU Academic',id:'p'}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:1,name:INPUT.space,profileId:'p',createdBy:'agent',ownership:'agent'}]})};
const taskSpace=async()=>task;
'''.replace("TRANSPORT",json.dumps((root / "account_pin_transport.mjs").as_uri())).replace("PYTHON",json.dumps(str(python))).replace("MISMATCH",json.dumps(mismatch))
    script = tmp_path / "probe.mjs"
    script.write_text(harness + (root / "ego_metadata_probe_v2.mjs").read_text(encoding="utf-8-sig") + '\nconsole.log("FETCHES:"+fetches); console.log("IDENTITY_EXPOSED:"+identityExposed);', encoding="utf-8")
    proc = subprocess.run(["node",str(script)],capture_output=True,text=True,timeout=20,check=True)
    assert all(secret not in proc.stdout + proc.stderr for secret in ("654321", "765432", "private_session"))
    assert ('"error":"session_changed"' if mismatch else '"status":"no_active_courses"') in proc.stdout
    assert f"FETCHES:{0 if mismatch else 1}" in proc.stdout
    assert "IDENTITY_EXPOSED:false" in proc.stdout
