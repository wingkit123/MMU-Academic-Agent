"""Run the fixed metadata probe against a fake local SDK; no browser/network."""
import json
import subprocess
from pathlib import Path
import pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "mmu_agent" / "ego_metadata_probe_v2.mjs"

@pytest.mark.parametrize("scenario,expected", [("normal", {"status":"ok", "courses_sampled":1, "assignments":1, "resources":1, "coverage":"visible_module_metadata_only"}), ("none", {"status":"no_active_courses"}), ("wrong_course", {"error":"state_identity_schema"}), ("string_id", {"status":"ok", "courses_sampled":1, "assignments":1, "resources":1, "coverage":"visible_module_metadata_only"}), ("leading_zero", {"error":"state_identity_schema"}), ("missing_visibility", {"error":"module_schema"}), ("multi", {"status":"ok", "courses_sampled":2, "assignments":2, "resources":2, "coverage":"visible_module_metadata_only"}), ("multi_failure", {"error":"moodle_error"}), ("denied", {"error":"moodle_error"}), ("missing_account", {"error":"account_unverified"}), ("account_change", {"error":"session_changed"}), ("key_change", {"error":"session_changed"}), ("state_account_change", {"error":"session_changed"}), ("between_requests", {"error":"session_changed"})])
def test_probe_returns_only_counts(tmp_path, scenario, expected):
    harness = r'''
const INPUT={origin:"http://127.0.0.1:1234",space:"test",profileId:"dedicated",maxCourses:2,mode:"synthetic"};
const scenario=SCENARIO;
globalThis.location={origin:INPUT.origin,protocol:new URL(INPUT.origin).protocol}; globalThis.M={cfg:{userId:scenario==="missing_account"?0:655381,sesskey:"secret_session"}};
globalThis.fetch=async(url,options)=>{
 const request=JSON.parse(options.body)[0]; const method=request.methodname;
 if(scenario==="between_requests" && method==="core_courseformat_get_state") throw Error("unexpected request");
 if(scenario==="account_change") M.cfg.userId=2;
 if(scenario==="key_change") M.cfg.sesskey="changed_secret";
 if(scenario==="state_account_change" && method==="core_courseformat_get_state") M.cfg.userId=2;
 if(method==="core_course_get_enrolled_courses_by_timeline_classification") return {ok:true,status:200,json:async()=>[{error:false,data:{courses:scenario==="none"?[]:scenario.startsWith("multi")?[{id:77,fullname:"private course"},{id:78,fullname:"private course"}]:[{id:77,fullname:"private course"}]}}]};
 if(scenario==="denied" || (scenario==="multi_failure" && request.args.courseid===78)) return {ok:true,status:200,json:async()=>[{error:true,exception:{message:"private error"}}]};
 const state={course:{id:scenario==="wrong_course"?78:scenario==="string_id"?"77":scenario==="leading_zero"?"077":request.args.courseid,statekey:"secret_session"},cm:[{name:"private assignment",id:123,module:"assign",visible:true,uservisible:true},{name:"private resource",id:124,module:"resource",visible:true,uservisible:true},{name:"hidden",id:125,module:"assign",visible:false,uservisible:true}]};
 if(scenario==="missing_visibility") delete state.cm[0].uservisible;
 return {ok:true,status:200,json:async()=>[{error:false,data:JSON.stringify(state)}]};
};
const page={url:async()=>INPUT.origin+"/my/",evaluate:async(fn,arg)=>{const result=await fn(arg); if(scenario==="between_requests" && arg.kind==="courses") M.cfg.userId=2; return result}};
const task={spaceId:1,ownership:"agent",pages:async()=>[page]};
const profiles=async()=>[{name:"MMU Academic",id:"dedicated"}];
const ego={listTaskSpaces:async()=>({taskSpaces:[{id:1,name:INPUT.space,profileId:"dedicated",ownership:"agent"}]})};
const taskSpace=async()=>task;
'''.replace("SCENARIO",json.dumps(scenario))
    path=tmp_path/"probe.mjs"; path.write_text(harness+TEMPLATE.read_text(encoding="utf-8-sig"),encoding="utf-8")
    result=subprocess.run(["node",str(path)],capture_output=True,text=True,timeout=10,check=True)
    assert "private" not in result.stdout and "secret_session" not in result.stdout and "123" not in result.stdout and "655381" not in result.stdout
    assert json.loads(result.stdout.removeprefix("MMU_METADATA:")) == expected
