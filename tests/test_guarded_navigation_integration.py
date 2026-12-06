"""Exercise origin restrictions against loopback servers only."""
import json
import os
import subprocess
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import pytest
from mmu_agent.ego_runtime import dedicated_profile_id


@pytest.mark.skipif(os.getenv("MMU_RUN_EGO_INTEGRATION") != "1", reason="requires dedicated installed Ego profile")
def test_guard_blocks_cross_origin_redirect(tmp_path):
    class Target(BaseHTTPRequestHandler):
        hits = 0
        def log_message(self, *args): pass
        def do_GET(self):
            type(self).hits += 1
            self.send_response(200); self.end_headers()
    target = ThreadingHTTPServer(("127.0.0.1", 0), Target)
    class Source(BaseHTTPRequestHandler):
        redirect = False
        normal_hits = 0
        redirect_hits = 0
        def log_message(self, *args): pass
        def do_GET(self):
            if type(self).redirect: type(self).redirect_hits += 1
            else: type(self).normal_hits += 1
            self.send_response(302 if type(self).redirect else 200)
            self.send_header("Cache-Control", "no-store")
            if type(self).redirect: self.send_header("Location", f"http://127.0.0.1:{target.server_port}/")
            self.end_headers()
            if not type(self).redirect: self.wfile.write(b"synthetic")
    source = ThreadingHTTPServer(("127.0.0.1", 0), Source)
    for server in (source, target): threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = dedicated_profile_id(); name = "MMU guard synthetic " + uuid.uuid4().hex
    origin = f"http://127.0.0.1:{source.server_port}"
    helper = (Path(__file__).resolve().parents[1] / "mmu_agent" / "intercepted_navigation.mjs").as_uri()
    script = tmp_path / "guard.mjs"
    body = '''
try {let t;if(INPUT.id===null){if((await ego.listTaskSpaces()).taskSpaces.some(s=>s.name===INPUT.name))throw Error("name conflict");t=await taskSpace(INPUT.name,{profileId:INPUT.profile});}else{const s=(await ego.listTaskSpaces()).taskSpaces.filter(s=>s.id===INPUT.id&&s.name===INPUT.name&&s.profileId===INPUT.profile&&s.createdBy==="agent"&&s.ownership==="agent");if(s.length!==1)throw Error("identity mismatch");t=await taskSpace(INPUT.id);if(t.spaceId!==INPUT.id)throw Error("identity mismatch");}const p=t.page("p1");await interceptedNavigate(p,INPUT.origin);console.log('MMU_GUARD:'+JSON.stringify({status:"allowed",id:t.spaceId}));}
catch(e){console.log('MMU_GUARD:'+JSON.stringify({status:"failed", code:String(e?.error_code||e?.code||"unknown"), message:String(e?.message||"").slice(0,180)}))}
'''
    def run(space_id):
        script.write_text('import {interceptedNavigate} from '+json.dumps(helper)+';\nconst INPUT='+json.dumps({"profile":profile,"name":name,"origin":origin,"id":space_id})+';\n'+body,encoding="utf-8")
        r = subprocess.run(["ego-browser","nodejs","-e","await import("+json.dumps(script.as_uri())+")"],capture_output=True,text=True,timeout=25,check=True)
        lines=[s.removeprefix("MMU_GUARD:") for s in (r.stdout+"\n"+r.stderr).splitlines() if s.startswith("MMU_GUARD:")]
        assert len(lines)==1
        return json.loads(lines[0])
    space_id = None
    try:
        first = run(None)
        assert first["status"]=="allowed"
        space_id = first["id"]
        assert Source.normal_hits >= 1
        Source.redirect=True
        second = run(space_id)
        assert second["status"]=="failed"
        assert Source.redirect_hits >= 1, second
        assert Target.hits==0
    finally:
        cleanup='const INPUT='+json.dumps({"name":name,"profile":profile,"id":space_id})+'; const s=(await ego.listTaskSpaces()).taskSpaces.filter(x=>(INPUT.id===null||x.id===INPUT.id)&&x.name===INPUT.name&&x.profileId===INPUT.profile&&x.createdBy==="agent"&&x.ownership==="agent");if(s.length===1){const t=await taskSpace(s[0].id);await t.finish({keep:[]})}'
        try: subprocess.run(["ego-browser","nodejs","-e",cleanup],capture_output=True,timeout=20,check=True)
        finally:
            for server in (source,target): server.shutdown();server.server_close()
