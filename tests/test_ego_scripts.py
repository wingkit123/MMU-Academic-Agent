"""Exercise fixed Ego scripts with fake SDK objects; no browser or network."""
import json
import subprocess
from pathlib import Path
import pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "mmu_agent" / "ego_session.mjs"

def synthetic_bridge_template():
    source = (TEMPLATE.parent / "ego_bridge.mjs").read_text(encoding="utf-8-sig")
    start = source.index("  let expectedUserId = null;")
    end = source.index("  let task, page, liveProfileId;", start)
    source = source[:start] + "  let expectedUserId = 1;\n" + source[end:]
    start = source.index("  async function checkIdentity(phase)")
    end = source.index("  async function requireIdentity(phase)", start)
    source = source[:start] + """  async function checkIdentity(phase) {
    if (phase === "before") globalThis[Symbol.for(localSession)] = () => true;
    return {verified:true};
  }
""" + source[end:]
    return source.replace('  async function verifySharedControl() {', '  async function verifySharedControl() {\n    if (INPUT.mode === "live") return;')

@pytest.mark.parametrize("scenario,expected", [("ok","ok"),("takeover","user_control"),("wrong_profile","space_unavailable"),("extra_unmanaged","space_unavailable"),("blob","origin_mismatch"),("malformed","invalid_response"),("error_extra","login_required")])
def test_shared_metadata_probe_returns_counts_only_and_checks_control(tmp_path, scenario, expected):
    template=(TEMPLATE.parent/"ego_metadata_probe_v2.mjs").read_text(encoding="utf-8-sig")
    start=template.index("  let enrolledUserId = null;")
    end=template.index("  if (INPUT.mode !== \"shared_session\")", start)
    template=template[:start]+"  let enrolledUserId = 1;\n"+template[end:]
    harness=r'''
const INPUT={profileId:"selected",spaceId:9,space:"bound",mode:"shared_session",origin:"https://ebwise.mmu.edu.my",maxCourses:1};
const scenario=SCENARIO;let checks=0,fetches=0;
globalThis.M={cfg:{userId:1,sesskey:"private_key"}};globalThis.location={origin:INPUT.origin,protocol:scenario==="blob"?"blob:":new URL(INPUT.origin).protocol};
const ego={listTaskSpaces:async()=>{checks++;return {taskSpaces:[{id:2,createdBy:"user",profileId:"selected"},{id:9,name:"bound",profileId:scenario==="wrong_profile"?"other":"selected",createdBy:"agent",ownership:scenario==="takeover"&&fetches>=1?"agentDelegatedToUser":"agent"}]}}};
globalThis.fetch=async(url,opts)=>{fetches++;const method=JSON.parse(opts.body)[0].methodname;const data=method==="core_courseformat_get_state"?JSON.stringify({course:{id:42},cm:[{name:"private assignment",module:"assign",visible:true,uservisible:true}]}):{courses:[{id:42,fullname:"private course"}]};return {ok:true,status:200,json:async()=>[{error:false,data}]}};
const page={label:"p1",targetId:"target1",url:async()=>INPUT.origin+"/my",evaluate:async(fn,args)=>scenario==="malformed"?{ids:["bad"],extra:"private"}:scenario==="error_extra"?{error:"login_required",extra:"private"}:fn(args)};const task={spaceId:9,ownership:"agent",pages:async()=>[page],tabs:async()=>scenario==="extra_unmanaged"?[{url:INPUT.origin+"/my",label:"p1",targetId:"target1"},{url:INPUT.origin+"/other"}]:[{url:INPUT.origin+"/my",label:"p1",targetId:"target1"}]};const taskSpace=async()=>task;
'''.replace("SCENARIO",json.dumps(scenario))
    path=tmp_path/"metadata.mjs";path.write_text(harness+template+'\nconsole.log("FETCHES:"+fetches);',encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    lines=proc.stdout.splitlines();result=json.loads(next(x.removeprefix("MMU_METADATA:") for x in lines if x.startswith("MMU_METADATA:")))
    assert result.get("error",result.get("status")) == expected
    assert "private" not in proc.stdout and "42" not in proc.stdout
    if scenario == "takeover": assert "FETCHES:1" in lines
    if scenario in {"extra_unmanaged","blob"}: assert "FETCHES:0" in lines

def test_shared_resume_does_not_adopt_after_identity_changes(tmp_path):
    template = (TEMPLATE.parent / "ego_shared_resume.mjs").read_text(encoding="utf-8-sig")
    harness = r'''
const INPUT={id:9,name:"bound",profileId:"selected"};let owner="agentDelegatedToUser",checks=0,adoptions=0;
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:2,createdBy:"user",profileId:"selected"},{id:9,name:"bound",profileId:"selected",createdBy:"agent",ownership:owner},...(checks>=2?[{id:10,name:"bound"}]:[])]})};
const page={url:async()=>{checks++;return "https://ebwise.mmu.edu.my/my/"}};
const task={spaceId:9,ownership:"agent",userPage:()=>page,tabs:async()=>[{url:"https://ebwise.mmu.edu.my/my/"}],pages:async()=>[],adopt:async(p)=>{adoptions++;return p},handOff:async()=>{owner="agentDelegatedToUser"}};
const takeOverTaskSpace=async()=>{owner="agent";return task}; const taskSpace=async()=>task;
'''
    path=tmp_path/"resume-drift.mjs";path.write_text(harness+template+'\nconsole.log("ADOPTIONS:"+adoptions);',encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    assert '"status":"uncertain"' in proc.stdout and "ADOPTIONS:0" in proc.stdout


@pytest.mark.parametrize("scenario,expected,claims,adoptions", [("one","finished_space_unavailable",0,0),("none","finished_space_unavailable",0,0),("multiple","finished_space_unavailable",0,0),("stale","finished_space_unavailable",0,0),("blob","finished_space_unavailable",0,0),("delegated","uncertain",0,0),("wrong_profile","uncertain",0,0)])
def test_explicit_resume_claims_only_exact_agent_space_and_one_moodle_tab(tmp_path, scenario, expected, claims, adoptions):
    template = (TEMPLATE.parent / "ego_shared_resume.mjs").read_text(encoding="utf-8-sig")
    harness = r'''
const INPUT={id:9,name:"bound",profileId:"selected"};const scenario=SCENARIO;let owner="user",claims=0,adoptions=0,handed=false,tabReads=0;
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:2,createdBy:"user",profileId:"selected"},{id:9,name:"bound",profileId:scenario==="wrong_profile"?"other":"selected",createdBy:scenario==="delegated"?"user":"agent",ownership:owner}]})};
const page={label:"p1",url:async()=>"https://ebwise.mmu.edu.my/my/"};
const task={spaceId:9,ownership:"agent",tabs:async()=>{tabReads++;return scenario==="none"?[]:Array(scenario==="multiple"?2:1).fill({url:scenario==="blob"?"blob:https://ebwise.mmu.edu.my/opaque":scenario==="stale"&&tabReads>1?"https://unrelated.test/":"https://ebwise.mmu.edu.my/my/",targetId:"tab1",label:adoptions?"p1":undefined,page:{}})},adopt:async()=>{adoptions++;return page},pages:async()=>[page],handOff:async()=>{owner="agentDelegatedToUser";handed=true}};
const claimTaskSpace=async()=>{claims++;owner="agent";return task};const taskSpace=async()=>task;const takeOverTaskSpace=async()=>task;
'''.replace("SCENARIO",json.dumps(scenario))
    path=tmp_path/"claim.mjs";path.write_text(harness+template+'\nconsole.log("METRICS:"+JSON.stringify({claims,adoptions}));',encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    lines=proc.stdout.splitlines();result=json.loads(next(x.removeprefix("MMU_SHARED_RESUME:") for x in lines if x.startswith("MMU_SHARED_RESUME:")))
    metrics=json.loads(next(x.removeprefix("METRICS:") for x in lines if x.startswith("METRICS:")))
    assert result["status"]==expected and metrics=={"claims":claims,"adoptions":adoptions}

@pytest.mark.parametrize("scenario,expected,hands", [("blank","handed_off",1),("no_transition","uncertain",1),("wrong","uncertain",0),("user","uncertain",0),("duplicate","uncertain",0),("takeover_during_inspect","uncertain",0)])
def test_shared_handoff_only_owns_exact_blank_space(tmp_path, scenario, expected, hands):
    template = (TEMPLATE.parent / "ego_shared_handoff.mjs").read_text(encoding="utf-8-sig")
    harness = r'''
const INPUT={id:9,name:"bound",profileId:"selected"}; const scenario=SCENARIO;let hands=0,owner=scenario==="user"?"user":"agent";
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:2,createdBy:"user",profileId:"selected"},{id:9,name:"bound",profileId:"selected",createdBy:"agent",ownership:owner},...(scenario==="duplicate"?[{id:9,name:"other"}]:[])]})};
const taskSpace=async()=>({spaceId:9,ownership:"agent",pages:async()=>{if(scenario==="takeover_during_inspect")owner="agentDelegatedToUser";return [{url:async()=>scenario==="wrong"?"https://other.test/":"about:blank"}]},handOff:async()=>{hands++;if(scenario!=="no_transition")owner="agentDelegatedToUser"}});
'''.replace("SCENARIO",json.dumps(scenario))
    path=tmp_path/"handoff.mjs";path.write_text(harness+template+'\nconsole.log("COUNT:"+hands);',encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    lines=proc.stdout.splitlines();result=json.loads(next(x.removeprefix("MMU_SHARED_HANDOFF:") for x in lines if x.startswith("MMU_SHARED_HANDOFF:")))
    assert result["status"]==expected and f"COUNT:{hands}" in lines

@pytest.mark.parametrize("scenario,expected", [("ok","agent_control"),("delegated","agent_control"),("user","user_control"),("takeover_no_transition","uncertain"),("handoff_no_transition","uncertain"),("drift","user_control"),("unreadable","user_control"),("extra_unmanaged","user_control"),("wrong_profile","uncertain"),("wrong_id","uncertain"),("duplicate_source","uncertain"),("duplicate_id","uncertain"),("duplicate_name","uncertain")])
def test_shared_resume_inspects_only_bound_spaces(tmp_path, scenario, expected):
    template = (TEMPLATE.parent / "ego_shared_resume.mjs").read_text(encoding="utf-8-sig")
    harness = r'''
const INPUT={id:9,name:"bound",profileId:"selected"};const scenario=SCENARIO;let owner=["user","delegated","takeover_no_transition","handoff_no_transition","drift","unreadable","extra_unmanaged"].includes(scenario)?"agentDelegatedToUser":"agent",urlChecks=0;
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:2,createdBy:"user",profileId:"selected"},{id:scenario==="wrong_id"?10:9,name:"bound",profileId:scenario==="wrong_profile"?"other":"selected",createdBy:"agent",ownership:owner},...(scenario==="duplicate_source"?[{id:2,createdBy:"user",profileId:"other"}]:[]),...(scenario==="duplicate_id"?[{id:9,name:"other"}]:[]),...(scenario==="duplicate_name"?[{id:11,name:"bound"}]:[])]})};
const page={label:"p1",url:async()=>scenario==="user"||scenario==="handoff_no_transition"||scenario==="drift"&&++urlChecks>1?"https://unrelated.test/":"https://ebwise.mmu.edu.my/my/"};
const task={spaceId:9,ownership:"agent",userPage:()=>page,tabs:async()=>Array(scenario==="extra_unmanaged"?2:1).fill({url:"https://ebwise.mmu.edu.my/my/",label:"p1"}),pages:async()=>scenario==="unreadable"?[page,{label:"p2",url:async()=>{throw Error("transport")}}]:[page],handOff:async()=>{if(scenario!=="handoff_no_transition")owner="agentDelegatedToUser"},adopt:async(p)=>p};
const taskSpace=async()=>task;const takeOverTaskSpace=async()=>{if(scenario!=="takeover_no_transition")owner="agent";return task};
'''.replace("SCENARIO", json.dumps(scenario))
    path=tmp_path/"resume.mjs";path.write_text(harness+template,encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    assert json.loads(proc.stdout.removeprefix("MMU_SHARED_RESUME:"))["status"] == expected

@pytest.mark.parametrize("scenario,created", [("ok", True), ("wrong_profile", False), ("name_collision", False), ("duplicate_source", False)])
def test_shared_space_creation_only_in_selected_profile(tmp_path, scenario, created):
    template = (TEMPLATE.parent / "ego_shared_create.mjs").read_text(encoding="utf-8-sig")
    harness = r'''
const INPUT={name:"MMU Academic shared-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",profileId:"selected"};
const scenario=SCENARIO; let creates=0;
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:2,createdBy:"user",profileId:scenario==="wrong_profile"?"other":"selected"},...(scenario==="duplicate_source"?[{id:2,createdBy:"user",profileId:"other"}]:[]),...(scenario==="name_collision"?[{id:8,name:INPUT.name}]:[]),...(creates?[{id:9,name:INPUT.name,createdBy:"agent",profileId:"selected",ownership:"agent"}]:[])]})};
const taskSpace=async(name,options)=>{if(name!==INPUT.name||options.profileId!=="selected") throw Error("wrong target"); creates++; return {spaceId:9}};
'''.replace("SCENARIO", json.dumps(scenario))
    path=tmp_path/"create.mjs"; path.write_text(harness+template+'\nconsole.log("COUNT:"+creates);', encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    lines=proc.stdout.splitlines(); result=json.loads(next(x.removeprefix("MMU_SHARED:") for x in lines if x.startswith("MMU_SHARED:")))
    assert (result.get("status") == "created") is created
    assert f"COUNT:{int(created)}" in lines

@pytest.mark.parametrize("scenario,expected", [("ok","ok"),("overloaded","moodle_error"),("blob","origin_mismatch"),("wrong_profile","space_mismatch"),("wrong_id","space_mismatch"),("user_control","user_control"),("user_created","space_mismatch"),("takeover","user_control"),("extra_unmanaged","space_mismatch"),("duplicate_source","space_mismatch"),("duplicate_id","space_mismatch"),("late_duplicate_name","space_mismatch")])
def test_shared_bridge_uses_only_bound_agent_space(tmp_path, scenario, expected):
    template = synthetic_bridge_template()
    harness = r'''
const INPUT={profileId:"selected",spaceId:9,space:"MMU Academic shared-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",function:"core_course_get_enrolled_courses_by_timeline_classification",health:false,mode:"shared_session",summaryOnly:true,origin:"https://ebwise.mmu.edu.my",params:{classification:"all",limit:1,offset:0}};
const scenario=SCENARIO; let checks=0,fetches=0; globalThis.M={cfg:{userId:1,sesskey:"secret"}}; globalThis.location={origin:INPUT.origin,protocol:scenario==="blob"?"blob:":new URL(INPUT.origin).protocol};
globalThis.fetch=async()=>{fetches++;return scenario==="overloaded"?{ok:false,status:503}:{ok:true,status:200,json:async()=>[{error:false,data:{courses:[]}}]}};
const page={label:"p1",targetId:"target1",url:async()=>INPUT.origin+"/my",evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:9,ownership:"agent",pages:async()=>[page],tabs:async()=>scenario==="extra_unmanaged"?[{url:INPUT.origin+"/my",label:"p1",targetId:"target1"},{url:INPUT.origin+"/other"}]:[{url:INPUT.origin+"/my",label:"p1",targetId:"target1"}]};
const ego={listTaskSpaces:async()=>{checks++; return {taskSpaces:[{id:2,createdBy:"user",profileId:"selected"},{id:scenario==="wrong_id"?10:9,name:INPUT.space,createdBy:scenario==="user_created"?"user":"agent",profileId:scenario==="wrong_profile"?"other":"selected",ownership:(scenario==="user_control" || scenario==="takeover" && checks>=4)?"agentDelegatedToUser":"agent"},...(scenario==="duplicate_source"?[{id:2,profileId:"other"}]:[]),...(scenario==="duplicate_id"?[{id:9,name:"other"}]:[]),...(scenario==="late_duplicate_name" && checks>=3?[{id:10,name:INPUT.space}]:[])]}}};
const taskSpace=async(id)=>{if(id!==9) throw Error("wrong task");return task};
'''.replace("SCENARIO",json.dumps(scenario))
    path=tmp_path/"bridge.mjs";path.write_text(harness+template+'\nconsole.log("FETCHES:"+fetches);',encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    lines=proc.stdout.splitlines();result=json.loads(next(x.removeprefix("MMU_RESULT:") for x in lines if x.startswith("MMU_RESULT:"))); assert result.get("error","ok") == expected
    assert "secret" not in proc.stdout
    if scenario == "overloaded": assert "FETCHES:1" in lines
    if scenario == "blob": assert "FETCHES:0" in lines

@pytest.mark.parametrize("course_id,module_id,expected", [(42, 1, "data"), (42, "1", "data"), (42, "01", "error"), (42, "9007199254740992", "error"), (43, 1, "error")])
def test_course_state_bridge_returns_only_visible_metadata(tmp_path, course_id, module_id, expected):
    template = synthetic_bridge_template()
    harness = r'''
const INPUT={profileId:"dedicated",function:"core_courseformat_get_state",health:false,mode:"live",origin:"https://ebwise.mmu.edu.my",space:"MMU Academic Agent",params:{courseid:COURSE}};
globalThis.M={cfg:{userId:1,sesskey:"synthetic_key"}}; globalThis.location={origin:INPUT.origin,protocol:new URL(INPUT.origin).protocol};
const state={course:{id:"42",statekey:"private_state"},cm:[{id:MODULE_ID,name:"Example",module:"assign",sectionnumber:2,visible:true,uservisible:true,url:"https://example.test/?token=private"},{id:2,name:"Hidden",module:"resource",sectionnumber:2,visible:false,uservisible:true}]};
globalThis.fetch=async()=>({ok:true,status:200,json:async()=>[{error:false,data:JSON.stringify(state)}]});
const page={url:async()=>INPUT.origin+"/my/",evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:1,ownership:"agent",pages:async()=>[page]};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated"}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:1,name:INPUT.space,profileId:"dedicated",createdBy:"agent",ownership:"agent"}]})}; const taskSpace=async()=>task;
'''.replace("COURSE", str(course_id)).replace("MODULE_ID",json.dumps(module_id))
    script = tmp_path / "state.mjs"; script.write_text(harness + template, encoding="utf-8")
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=10, check=True)
    assert "private" not in proc.stdout and "Hidden" not in proc.stdout
    result = json.loads(proc.stdout.removeprefix("MMU_RESULT:"))
    assert expected in result
    if expected == "data":
        assert result["data"]["assignments"] == [{"id":1,"name":"Example","module":"assign","sectionnumber":2}]
        assert result["data"]["materials"] == [] and result["data"]["complete"] is False

@pytest.mark.parametrize("scenario,expected", [
    ("managed", "agent_control"), ("unmanaged", "agent_control"),
    ("wrong", "wrong_page"), ("ambiguous", "ambiguous_page"),
])
def test_resume_selects_user_page_without_touching_other_profiles(tmp_path, scenario, expected):
    harness = r'''
const INPUT={action:"resume",name:"MMU Academic Agent",profileId:"dedicated"};
const scenario=SCENARIO;
let handoffs=0, adopted=0;
const base={label:"p1",targetId:"target1",url:async()=>scenario==="unmanaged" ? "https://login.example/" : "https://ebwise.mmu.edu.my/my/"};
const user={label:scenario==="unmanaged" ? undefined : "p1",targetId:scenario==="unmanaged"?"target2":"target1",url:async()=>scenario==="wrong" ? "https://login.example/" : "https://ebwise.mmu.edu.my/my/"};
const task={spaceId:9,userPage:()=>user,pages:async()=>scenario==="ambiguous" ? [base,base] : adopted ? [base,user] : [base],adopt:async(p)=>{adopted++;return p},handOff:async()=>{handoffs++}};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated",isDefault:false}];
let owner="agentDelegatedToUser";
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:9,name:"MMU Academic Agent",profileId:"dedicated",createdBy:"agent",ownership:owner}]})};
const takeOverTaskSpace=async()=>{owner="agent";return task};
'''.replace("SCENARIO", json.dumps(scenario))
    script = tmp_path / "fake.mjs"
    script.write_text(harness + TEMPLATE.read_text(encoding="utf-8-sig") + '\nconsole.log("METRICS:"+JSON.stringify({handoffs,adopted}));', encoding="utf-8")
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=10, check=True)
    lines = proc.stdout.splitlines()
    result = json.loads(next(line.removeprefix("MMU_SESSION:") for line in lines if line.startswith("MMU_SESSION:")))
    metrics = json.loads(next(line.removeprefix("METRICS:") for line in lines if line.startswith("METRICS:")))
    assert result.get("status", result.get("error")) == expected
    assert metrics["handoffs"] == (1 if scenario in {"wrong", "ambiguous"} else 0)
    assert metrics["adopted"] == (1 if scenario == "unmanaged" else 0)

@pytest.mark.parametrize("scenario,expected,navs,handoffs", [
    ("new", "session_not_prepared", 0, 0),
    ("existing", "handed_off", 0, 1),
    ("ambiguous", "ambiguous_page", 0, 0),
    ("wrong", "wrong_page", 0, 0),
    ("user", "user_control", 0, 0),
])
def test_prepare_hands_off_without_navigation(tmp_path, scenario, expected, navs, handoffs):
    harness = r'''
const INPUT={action:"prepare",name:"MMU Academic Agent",profileId:"dedicated"};
const scenario=SCENARIO;
let navigations=0, hands=0, spaceCalls=0;
const page={label:"p1",url:async()=>scenario==="new" ? "about:blank" : scenario==="wrong" ? "https://unrelated.example/" : "https://ebwise.mmu.edu.my/my/",goto:async()=>{navigations++}};
const task={spaceId:9,pages:async()=>scenario==="ambiguous"?[page,page]:[page],handOff:async()=>{hands++}};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated",isDefault:false}];
let lookups=0;
const ego={listTaskSpaces:async()=>({taskSpaces: scenario==="new" && lookups++===0 ? [] : [{id:9,name:"MMU Academic Agent",profileId:"dedicated",createdBy:"agent",ownership:scenario==="user"?"agentDelegatedToUser":"agent"}]})};
const taskSpace=async()=>{spaceCalls++;return task};
'''.replace("SCENARIO",json.dumps(scenario))
    script = tmp_path / "prepare.mjs"
    script.write_text(harness + TEMPLATE.read_text(encoding="utf-8-sig") + '\nconsole.log("METRICS:"+JSON.stringify({navigations,hands,spaceCalls}));', encoding="utf-8")
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=10, check=True)
    lines = proc.stdout.splitlines()
    result = json.loads(next(line.removeprefix("MMU_SESSION:") for line in lines if line.startswith("MMU_SESSION:")))
    metrics = json.loads(next(line.removeprefix("METRICS:") for line in lines if line.startswith("METRICS:")))
    assert result.get("status", result.get("error")) == expected
    assert metrics == {"navigations":navs, "hands":handoffs, "spaceCalls": 0 if scenario in {"new", "user"} else 1}


def test_bridge_redacts_secret_in_object_keys_and_encoded_values(tmp_path):
    template = synthetic_bridge_template()
    harness = r'''
const INPUT={profileId:"dedicated",function:"core_course_get_enrolled_courses_by_timeline_classification",health:false,mode:"live",origin:"https://ebwise.mmu.edu.my",space:"MMU Academic Agent",params:{classification:"all",limit:1,offset:0}};
const secret="secret/+?";
globalThis.M={cfg:{userId:1,sesskey:secret}};
globalThis.location={origin:INPUT.origin,protocol:new URL(INPUT.origin).protocol};
globalThis.fetch=async()=>({ok:true,status:200,json:async()=>[{error:false,data:{["key_"+secret]:"value",info:encodeURIComponent(secret),lower:encodeURIComponent(secret).replace(/%[0-9A-F]{2}/g,x=>x.toLowerCase()),nested:{token:"fake",safe:"okay"}}}]});
const page={url:async()=>INPUT.origin+"/my/",evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:1,ownership:"agent",pages:async()=>[page]};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated",isDefault:false}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:1,name:INPUT.space,profileId:"dedicated",createdBy:"agent",ownership:"agent"}]})};
const taskSpace=async()=>task;
'''
    script = tmp_path / "bridge.mjs"
    script.write_text(harness + template, encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=10, check=True)
    assert "secret/+?" not in result.stdout
    assert "secret%2F%2B%3F" not in result.stdout
    assert "secret%2f%2b%3f" not in result.stdout
    assert '"token"' not in result.stdout
    assert '"safe":"okay"' in result.stdout


def test_summary_mode_never_emits_course_content_from_page(tmp_path):
    template = synthetic_bridge_template()
    harness = r'''
const INPUT={profileId:"dedicated",function:"core_course_get_enrolled_courses_by_timeline_classification",health:false,mode:"live",summaryOnly:true,origin:"https://ebwise.mmu.edu.my",space:"MMU Academic Agent",params:{classification:"all",limit:1,offset:0}};
globalThis.M={cfg:{userId:1,sesskey:"synthetic_key"}};
globalThis.location={origin:INPUT.origin,protocol:new URL(INPUT.origin).protocol};
globalThis.fetch=async()=>({ok:true,status:200,json:async()=>[{error:false,data:{courses:[{fullname:"private course",id:987}],nextoffset:1}}]});
const page={url:async()=>INPUT.origin+"/my/",evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:1,ownership:"agent",pages:async()=>[page]};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated",isDefault:false}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:1,name:INPUT.space,profileId:"dedicated",createdBy:"agent",ownership:"agent"}]})};
const taskSpace=async()=>task;
'''
    script = tmp_path / "summary.mjs"
    script.write_text(harness + template, encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=10, check=True)
    assert "private course" not in result.stdout
    assert "987" not in result.stdout
    assert json.loads(result.stdout.removeprefix("MMU_RESULT:"))["data"] == {"item_count": 1}

@pytest.mark.parametrize("payload,expected", [
    ({"events": [{"name": "private task", "id": 531}]}, {"data": {"item_count": 1}}),
    ({"events": []}, {"data": {"item_count": 0}}),
    ({"events": {"private": "task"}}, {"error": "invalid_response"}),
    ({"unexpected": ["private task"]}, {"error": "invalid_response"}),
])
def test_calendar_summary_emits_only_count_or_safe_error(tmp_path, payload, expected):
    template = synthetic_bridge_template()
    harness = r'''
const INPUT={profileId:"dedicated",function:"core_calendar_get_action_events_by_timesort",health:false,mode:"live",summaryOnly:true,origin:"https://ebwise.mmu.edu.my",space:"MMU Academic Agent",params:{timesortfrom:0,aftereventid:0,limitnum:10}};
globalThis.M={cfg:{userId:1,sesskey:"synthetic_key"}};
globalThis.location={origin:INPUT.origin,protocol:new URL(INPUT.origin).protocol};
globalThis.fetch=async()=>({ok:true,status:200,json:async()=>[{error:false,data:PAYLOAD}]});
const page={url:async()=>INPUT.origin+"/my/",evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:1,ownership:"agent",pages:async()=>[page]};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated",isDefault:false}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:1,name:INPUT.space,profileId:"dedicated",createdBy:"agent",ownership:"agent"}]})};
const taskSpace=async()=>task;
'''.replace("PAYLOAD",json.dumps(payload))
    script = tmp_path / "calendar-summary.mjs"
    script.write_text(harness + template, encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=10, check=True)
    assert "private" not in result.stdout and "531" not in result.stdout
    assert json.loads(result.stdout.removeprefix("MMU_RESULT:")) == expected


def test_resume_already_agent_owned_dedicated_space(tmp_path):
    harness = r'''
const INPUT={action:"resume",name:"MMU Academic Agent",profileId:"dedicated"};
const page={label:"p1",targetId:"target1",url:async()=>"https://ebwise.mmu.edu.my/my/"};
const task={spaceId:9,pages:async()=>[page],handOff:async()=>{throw Error("unexpected handoff")}};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated",isDefault:true}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:9,name:"MMU Academic Agent",profileId:"dedicated",createdBy:"agent",ownership:"agent"}]})};
const taskSpace=async()=>task;
const takeOverTaskSpace=async()=>{throw Error("unexpected takeover")};
'''
    script = tmp_path / "agent.mjs"
    script.write_text(harness + TEMPLATE.read_text(encoding="utf-8-sig"), encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=10, check=True)
    assert json.loads(result.stdout.removeprefix("MMU_SESSION:")) == {"status":"agent_control"}


@pytest.mark.parametrize("actual_profile,expected,claims", [
    ("bound", {"status": "agent_control"}, 1),
    ("different", {"error": "space_mismatch"}, 0),
])
def test_explicit_claim_preserves_tabs_and_requires_exact_profile(tmp_path, actual_profile, expected, claims):
    harness = r'''
let claims = 0;
const INPUT = {action:"claim", name:"designated", approvedUserSpace:{id:2, profileId:"bound"}};
const entry = {id:2,name:"designated",profileId:ACTUAL_PROFILE,createdBy:"user",ownership:"user"};
const ego = {listTaskSpaces:async()=>({taskSpaces:[{...entry}]})};
const profiles = async()=>[{id:"bound"},{id:"different"}];
const claimTaskSpace = async(id)=>{
  if (id !== 2) throw Error("unexpected claim");
  claims++;
  entry.ownership = "agent";
  return {spaceId:id,ownership:"agent",tabs:async()=>[
    {url:"https://ebwise.mmu.edu.my/my/",targetId:"moodle",page:{}},
    {url:"about:blank",targetId:"other",page:{}},
  ],adopt:async(page)=>({targetId:"moodle"})};
};
'''.replace("ACTUAL_PROFILE", json.dumps(actual_profile))
    script = tmp_path / "designated-claim.mjs"
    script.write_text(harness + TEMPLATE.read_text(encoding="utf-8-sig") + '\nconsole.log(claims);', encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=10, check=True)
    receipt, total = result.stdout.splitlines()
    assert json.loads(receipt.removeprefix("MMU_SESSION:")) == expected
    assert int(total) == claims

@pytest.mark.parametrize("scenario,expected,space_calls,handoffs", [
    ("missing", "session_not_prepared", 0, 0),
    ("existing", "handed_off", 1, 1),
])
def test_recovery_reuses_only_existing_dedicated_space(tmp_path, scenario, expected, space_calls, handoffs):
    harness = r'''
const INPUT={action:"recover",name:"MMU Academic Agent",profileId:"dedicated"};
const scenario=SCENARIO;
let created=false, spaceCalls=0, handoffs=0;
const page={url:async()=>"about:blank",goto:async()=>{throw Error("unexpected navigation")},evaluate:async()=>{throw Error("unexpected page evaluation")}};
const task={spaceId:9,pages:async()=>[page],handOff:async()=>{handoffs++}};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated",isDefault:false}];
const entry={id:9,name:"MMU Academic Agent",profileId:"dedicated",createdBy:"agent",ownership:"agent"};
const ego={listTaskSpaces:async()=>({taskSpaces:scenario==="existing"||created?[entry]:[]})};
const taskSpace=async()=>{spaceCalls++;created=true;return task};
'''.replace("SCENARIO",json.dumps(scenario))
    script=tmp_path/"recover.mjs"; script.write_text(harness+TEMPLATE.read_text(encoding="utf-8-sig")+'\nconsole.log("METRICS:"+JSON.stringify({spaceCalls,handoffs}));',encoding="utf-8")
    proc=subprocess.run(["node",str(script)],capture_output=True,text=True,timeout=10,check=True)
    lines=proc.stdout.splitlines()
    result=json.loads(next(line.removeprefix("MMU_SESSION:") for line in lines if line.startswith("MMU_SESSION:")))
    assert result.get("status",result.get("error")) == expected
    metrics=json.loads(next(line.removeprefix("METRICS:") for line in lines if line.startswith("METRICS:")))
    assert metrics == {"spaceCalls":space_calls,"handoffs":handoffs}, (result, metrics)


def test_bridge_rejects_moodle_logged_out_page_even_with_session_key(tmp_path):
    template = synthetic_bridge_template()
    harness = r'''
const INPUT={profileId:"dedicated",function:"core_course_get_enrolled_courses_by_timeline_classification",health:false,mode:"live",summaryOnly:true,origin:"https://ebwise.mmu.edu.my",space:"MMU Academic Agent",params:{classification:"all",limit:1,offset:0}};
globalThis.M={cfg:{userId:1,sesskey:"guest_key"}}; globalThis.location={origin:INPUT.origin,protocol:new URL(INPUT.origin).protocol};
globalThis.document={body:{classList:{contains:(v)=>v==="notloggedin"}}};
globalThis.fetch=async()=>{throw Error("must not fetch")};
const page={url:async()=>INPUT.origin+"/my/",evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:1,ownership:"agent",pages:async()=>[page]};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated"}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:1,name:INPUT.space,profileId:"dedicated",createdBy:"agent",ownership:"agent"}]})};
const taskSpace=async()=>task;
'''
    path=tmp_path/"loggedout.mjs"; path.write_text(harness+template,encoding="utf-8")
    result=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    assert json.loads(result.stdout.removeprefix("MMU_RESULT:")) == {"error":"login_required"}
    assert "guest_key" not in result.stdout

@pytest.mark.parametrize("scenario,expected,claims", [("ok", "ok", 1), ("busy", "user_control", 0), ("wrong_profile", "space_mismatch", 0), ("ambiguous", "ambiguous_page", 1)])
def test_user_space_bridge_claims_only_explicit_space(tmp_path, scenario, expected, claims):
    template = synthetic_bridge_template()
    harness = r'''
const INPUT={profileId:"selected",function:"core_course_get_enrolled_courses_by_timeline_classification",health:false,mode:"user_space",summaryOnly:true,origin:"https://ebwise.mmu.edu.my",params:{classification:"all",limit:1,offset:0}};
const scenario=SCENARIO; let claims=0;
globalThis.M={cfg:{userId:1,sesskey:"guest_secret"}}; globalThis.location={origin:INPUT.origin,protocol:new URL(INPUT.origin).protocol};
globalThis.fetch=async()=>({ok:true,status:200,json:async()=>[{error:false,data:{courses:[{id:1,fullname:"private"}]}}]});
const page={label:"p1",targetId:"target1",url:async()=>INPUT.origin+"/my",evaluate:async(fn,arg)=>fn(arg)};
const task={spaceId:2,ownership:"agent",tabs:async()=>scenario==="ambiguous"?[{url:INPUT.origin,label:"p1"},{url:INPUT.origin,label:"p2"}]:[{url:INPUT.origin,label:"p1"}],page:()=>page};
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:2,createdBy:"user",profileId:scenario==="wrong_profile"?"other":"selected",ownership:claims?"agent":scenario==="busy"?"agentDelegatedToUser":"user"}]})};
const claimTaskSpace=async()=>{claims++;return task};
'''.replace("SCENARIO",json.dumps(scenario))
    path=tmp_path/"space2.mjs"; path.write_text(harness+template+'\nconsole.log("CLAIMS:"+claims);',encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    lines=proc.stdout.splitlines(); result=json.loads(next(x.removeprefix("MMU_RESULT:") for x in lines if x.startswith("MMU_RESULT:")))
    assert result.get("error", "ok") == expected
    assert result["claimedUserSpace"] is (claims == 1)
    assert next(x for x in lines if x.startswith("CLAIMS:")) == f"CLAIMS:{claims}"
    assert "private" not in proc.stdout and "guest_secret" not in proc.stdout

@pytest.mark.parametrize("ownership,profile,expected,finishes", [("agent","selected","returned",1),("user","selected","user_control",0),("agentDelegatedToUser","selected","user_control",0),("agent","other","failed",0)])
def test_user_space_cleanup_preserves_tabs_and_never_steals_control(tmp_path, ownership, profile, expected, finishes):
    template=(TEMPLATE.parent/"ego_space2_finish.mjs").read_text(encoding="utf-8-sig")
    harness=r'''
const INPUT={profileId:"selected"}; const ownership=OWNERSHIP, profile=PROFILE; let count=0;
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:2,createdBy:"user",profileId:profile,ownership}]})};
const taskSpace=async()=>({finish:async(opts)=>{if(opts.keep!=="all") throw Error("unsafe"); count++}});
'''.replace("OWNERSHIP",json.dumps(ownership)).replace("PROFILE",json.dumps(profile))
    path=tmp_path/"finish.mjs";path.write_text(harness+template+'\nconsole.log("COUNT:"+count);',encoding="utf-8")
    proc=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    lines=proc.stdout.splitlines(); result=json.loads(next(x.removeprefix("MMU_FINISH:") for x in lines if x.startswith("MMU_FINISH:")))
    assert result["status"]==expected
    assert next(x for x in lines if x.startswith("COUNT:"))==f"COUNT:{finishes}"
