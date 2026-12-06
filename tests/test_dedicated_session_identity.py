import json
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario,expected,handoffs,takeovers,adoptions", [
    ("prepare_user_created", "space_mismatch", 0, 0, 0),
    ("prepare_wrong_handle", "space_mismatch", 0, 0, 0),
    ("recover_user_collision", "space_mismatch", 0, 0, 0),
    ("resume_user_created", "space_mismatch", 0, 0, 0),
    ("resume_agent_wrong_page", "wrong_page", 0, 0, 0),
    ("resume_replaced_target", "space_mismatch", 1, 1, 0),
    ("resume_wrong_handle", "recovery_required", 0, 1, 0),
    ("resume_duplicate_id", "space_mismatch", 0, 0, 0),
    ("resume_target_drift_before_adopt", "space_mismatch", 1, 1, 0),
    ("prepare_handle_drift", "space_mismatch", 0, 0, 0),
    ("recover_handle_drift", "space_mismatch", 0, 0, 0),
])
def test_dedicated_session_avoids_foreign_spaces_and_targets(tmp_path, scenario, expected, handoffs, takeovers, adoptions):
    template = (Path(__file__).resolve().parents[1] / "mmu_agent" / "ego_session.mjs").read_text(encoding="utf-8-sig")
    script = r'''
const scenario=SCENARIO;
const action=scenario.startsWith('prepare')?'prepare':scenario.startsWith('recover')?'recover':'resume';
const INPUT={action,name:'MMU Academic Agent',profileId:'p'}; let checks=0,handoffs=0,takeovers=0,adoptions=0;
let owner=['resume_replaced_target','resume_wrong_handle','resume_duplicate_id','resume_target_drift_before_adopt'].includes(scenario)?'agentDelegatedToUser':'agent';
const createdBy=scenario.includes('user_created') || scenario==='recover_user_collision'?'user':'agent';
const base={label:'p1',targetId:'targetA',url:async()=>scenario==='recover_handle_drift'?'about:blank':['resume_agent_wrong_page','resume_target_drift_before_adopt'].includes(scenario)?'https://other.test/':'https://ebwise.mmu.edu.my/my/'};
const user={label:scenario==='resume_target_drift_before_adopt'?undefined:'p1',targetId:'targetB',url:async()=>'https://ebwise.mmu.edu.my/my/'};
const task={spaceId:['prepare_wrong_handle','resume_wrong_handle'].includes(scenario)?10:9,pages:async()=>{if(scenario.endsWith('handle_drift'))task.spaceId=10;return [base]},userPage:()=>user,adopt:async p=>{adoptions++;return p},handOff:async()=>{handoffs++}};
const profiles=async()=>[{name:'MMU Academic',id:'p'}];
const ego={listTaskSpaces:async()=>{checks++;if(scenario==='resume_target_drift_before_adopt'&&checks===4) user.targetId='targetC';return {taskSpaces:[{id:scenario.endsWith('handle_drift')&&task.spaceId===10?10:9,name:'MMU Academic Agent',profileId:'p',createdBy,ownership:owner},...(scenario==='resume_duplicate_id'?[{id:9,name:'other',profileId:'p',createdBy:'agent',ownership:owner}]:[])]}}};
const taskSpace=async()=>task;
const takeOverTaskSpace=async()=>{takeovers++;owner='agent';return task};
'''.replace("SCENARIO", json.dumps(scenario))
    path = tmp_path / "identity.mjs"
    path.write_text(script + template + '\nconsole.log("COUNTS:"+JSON.stringify({handoffs,takeovers,adoptions}));', encoding="utf-8")
    proc = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=10, check=True)
    lines = proc.stdout.splitlines()
    result = json.loads(next(line.removeprefix("MMU_SESSION:") for line in lines if line.startswith("MMU_SESSION:")))
    counts = json.loads(next(line.removeprefix("COUNTS:") for line in lines if line.startswith("COUNTS:")))
    assert result.get("error") == expected
    assert counts == {"handoffs": handoffs, "takeovers": takeovers, "adoptions": adoptions}
