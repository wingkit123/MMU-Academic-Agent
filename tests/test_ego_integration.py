"""Local fixture only. Set MMU_RUN_EGO_INTEGRATION=1 to exercise the installed browser."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from mmu_agent.backends import EgoBackend
from mmu_agent.client import MoodleError

class Handler(BaseHTTPRequestHandler):
    calls = []
    expired = False
    failures = 0
    limited = False
    moodle_expired = False
    redirect_port = None
    def log_message(self, *args): pass
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
        self.wfile.write(b'<script>window.M={cfg:{userId:1,sesskey:"synthetic_secret"}}</script>synthetic fixture')
    def do_POST(self):
        if Handler.redirect_port:
            self.send_response(302); self.send_header("Location", f"http://127.0.0.1:{Handler.redirect_port}/leak"); self.end_headers(); return
        if Handler.moodle_expired:
            body = json.dumps([{"error": True, "exception": {"errorcode": "invalidsesskey", "message": "synthetic_secret"}}]).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body); return
        if Handler.limited:
            self.send_error(429); return
        if Handler.failures:
            Handler.failures -= 1; self.send_error(503); return
        if Handler.expired:
            self.send_error(403); return
        from urllib.parse import urlsplit, parse_qs
        parsed = urlsplit(self.path)
        if parsed.path != "/lib/ajax/service.php" or parse_qs(parsed.query).get("sesskey") != ["synthetic_secret"]:
            self.send_error(403); return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = request[0]["methodname"]
        Handler.calls.append(method)
        if method == "core_courseformat_get_state":
            data = json.dumps({"course": {"id": 101, "statekey": "synthetic_secret"}, "cm": [{"id": 2, "name": "Synthetic assignment", "module": "assign", "sectionnumber": 1, "visible": True, "uservisible": True}, {"id": 3, "name": "Synthetic file", "module": "resource", "sectionnumber": 1, "visible": True, "uservisible": True}]})
        else:
            data = {"courses": [{"id": 101, "fullname": "Synthetic", "sesskey": "synthetic_secret"}]} if method.startswith("core_course_") else {"events": [{"id": 5, "name": "Synthetic task"}]}
        body = json.dumps([{"error": False, "data": data}]).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

@pytest.mark.skipif(os.getenv("MMU_RUN_EGO_INTEGRATION") != "1", reason="requires dedicated installed Ego profile")
def test_ego_synthetic_end_to_end(monkeypatch):
    Handler.calls = []
    Handler.expired = False
    Handler.failures = 0
    Handler.limited = False
    Handler.moodle_expired = False
    Handler.redirect_port = None
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    backend = EgoBackend(_test_origin=f"http://127.0.0.1:{http.server_port}")
    try:
        course = backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":0})
        assert course["courses"][0] == {"id":101, "fullname":"Synthetic"}
        assert backend.call("core_calendar_get_action_events_by_timesort", {"timesortfrom":0, "aftereventid":0, "limitnum":25})["events"][0]["id"] == 5
        assert len(Handler.calls) == 2
        from mmu_agent import server
        monkeypatch.setattr(server, "ego_client", backend)
        monkeypatch.setenv("MMU_BACKEND", "ego")
        monkeypatch.setenv("MMU_ALLOW_REAL_DATA", "yes")
        monkeypatch.setenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "yes")
        # Exercise synthetic response adapters directly; production MCP dispatch remains gated.
        monkeypatch.setattr(server, "execute", lambda function, params=None, *, refresh=False: backend.call(function, params, refresh=refresh))
        assert server.health_check()["status"] == "session_present_unverified"
        assert server.get_courses()["courses"][0]["id"] == 101
        assert server.get_deadlines()["events"][0]["id"] == 5
        assert backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":0}) == course
        assert len(Handler.calls) == 2
        assignment = server.get_assignments(101)
        material = server.get_course_materials(101)
        assert assignment["items"][0]["name"] == "Synthetic assignment" and assignment["complete"] is False
        assert material["items"][0]["name"] == "Synthetic file" and material["complete"] is False
        assert "synthetic_secret" not in str(assignment) + str(material)
        from mmu_agent.ego_metadata_probe import probe
        summary = probe(_test_origin=f"http://127.0.0.1:{http.server_port}", _test_space="MMU Academic synthetic bridge")
        assert summary == {"status":"ok", "courses_sampled":1, "assignments":1, "resources":1, "coverage":"visible_module_metadata_only"}
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(backend.call, "core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":n}, refresh=True) for n in (1, 2)]
            assert all(f.result()["courses"][0]["id"] == 101 for f in futures)
        import subprocess
        import sys
        child_code = "from mmu_agent.backends import EgoBackend; import sys; b=EgoBackend(_test_origin='http://127.0.0.1:'+sys.argv[1]); r=b.call('core_calendar_get_action_events_by_timesort', {'timesortfrom':0,'aftereventid':0,'limitnum':25}); print(len(r['events']))"
        child = subprocess.run([sys.executable, "-c", child_code, str(http.server_port)], capture_output=True, text=True, timeout=35, check=True)
        assert child.stdout.strip() == "1"
        Handler.failures = 1
        assert backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":7}, refresh=True)["courses"][0]["id"] == 101
        assert Handler.failures == 0
        Handler.limited = True
        with pytest.raises(MoodleError) as limited:
            backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":0}, refresh=True)
        assert limited.value.code == "rate_limited"
        Handler.limited = False
        class RedirectTarget(BaseHTTPRequestHandler):
            seen = 0
            def log_message(self, *args): pass
            def do_GET(self):
                type(self).seen += 1
                self.send_response(200); self.end_headers()
            def do_POST(self):
                type(self).seen += 1
                self.send_response(200); self.end_headers()
        other = ThreadingHTTPServer(("127.0.0.1", 0), RedirectTarget)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        try:
            Handler.redirect_port = other.server_port
            with pytest.raises(MoodleError):
                backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":9}, refresh=True)
            assert RedirectTarget.seen == 0
        finally:
            Handler.redirect_port = None
            other.shutdown(); other.server_close()
        Handler.moodle_expired = True
        with pytest.raises(MoodleError) as expired_in_body:
            backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":0}, refresh=True)
        assert expired_in_body.value.code == "login_required"
        assert "synthetic_secret" not in str(expired_in_body.value)
        Handler.moodle_expired = False
        Handler.expired = True
        with pytest.raises(MoodleError) as expired:
            backend.call("core_course_get_enrolled_courses_by_timeline_classification", {"classification":"all", "limit":25, "offset":0}, refresh=True)
        assert expired.value.code == "login_required"
        with pytest.raises(MoodleError): backend.call("core_course_get_contents")
    finally:
        http.shutdown(); http.server_close()
        import subprocess
        cleanup = "const s=(await ego.listTaskSpaces()).taskSpaces.find(x=>x.name==='MMU Academic synthetic bridge' && x.profileId==='Profile 3' && x.ownership==='agent'); if(s){const t=await taskSpace(s.id); await t.finish({keep:[]})}"
        subprocess.run(["ego-browser", "nodejs", "-e", cleanup], capture_output=True, timeout=20, check=True)

