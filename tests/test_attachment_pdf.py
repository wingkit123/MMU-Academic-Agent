import base64
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from mmu_agent import attachment_pdf


def test_pdf_parser_rejects_invalid_and_handles_textless_pdf():
    pypdf = pytest.importorskip("pypdf")
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=100, height=100)
    output = io.BytesIO()
    writer.write(output)
    for data, expected in [(b"%PDF-not-a-real-pdf", "invalid_pdf"), (output.getvalue(), "no_text")]:
        result = subprocess.run([sys.executable, "-m", "mmu_agent.pdf_extract"], input=data,
                                capture_output=True, timeout=10, check=True)
        assert json.loads(result.stdout)["status"] == expected


def test_attachment_receipt_is_redacted_and_requires_fresh_snapshot(monkeypatch):
    pytest.importorskip("pypdf")
    from contextlib import contextmanager
    locked = {"active": False}
    @contextmanager
    def lock():
        locked["active"] = True
        try:
            yield
        finally:
            locked["active"] = False
    monkeypatch.setattr(attachment_pdf, "_require_sync_opt_in", lambda: None)
    monkeypatch.setattr(attachment_pdf, "_acquisition_lock", lock)
    monkeypatch.setattr(attachment_pdf, "load_pin", lambda: "1")
    monkeypatch.setattr(attachment_pdf, "_read_snapshot", lambda pin: {
        "paused": False, "courses": [{"id": 3}], "assignments": [{"id": 7, "course_id": 3}]})
    monkeypatch.setattr(attachment_pdf, "snapshot_status", lambda *_: {"freshness": "fresh_snapshot"})
    payload = {"status": "attachment_pdf", "id": 7, "source_url": "https://local.example/private.pdf",
               "size": 8, "base64": base64.b64encode(b"%PDF-abc").decode()}
    class Backend:
        def call(self, *args, **kwargs):
            assert kwargs["_rendered"]["assignmentCourseId"] == 3
            return payload
    monkeypatch.setattr(attachment_pdf, "EgoBackend", Backend)
    monkeypatch.setattr(attachment_pdf.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a[0], 0, json.dumps({"status": "parsed", "pages": 1, "text": "private content"}).encode(), b""))
    receipt = attachment_pdf.capture(7)
    assert receipt["status"] == "parsed" and receipt["pages"] == 1
    assert "private" not in json.dumps(receipt)
    assert attachment_pdf.capture(7, local_content=True)["record"]["text"] == "private content"
    def track(pin, observations, *, observed_at):
        assert locked["active"]
        assert pin == "1" and set(observations) == {"assign-pdf:7"}
        assert set(observations["assign-pdf:7"]) == {"source_url", "sha256"}
        return {"assign-pdf:7": "baseline_created"}
    monkeypatch.setattr(attachment_pdf, "track_observations", track)
    assert attachment_pdf.capture(7, track_changes=True)["content_change"] == "baseline_created"
    assert attachment_pdf.capture(8)["status"] == "assignment_not_in_snapshot"
    monkeypatch.setattr(attachment_pdf, "snapshot_status", lambda *_: {"freshness": "stale"})
    assert attachment_pdf.capture(7)["status"] == "fresh_unpaused_snapshot_required"


def test_pdf_fetch_requires_visible_unique_same_context_file_and_caps_response():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js unavailable")
    uri = (Path(__file__).resolve().parents[1] / "mmu_agent/ego_rendered_content.mjs").as_uri()
    script = f"import {{readRenderedContent}} from {json.dumps(uri)};\n" + r"""
const origin = 'https://local.example';
globalThis.location = new URL(origin + '/mod/assign/view.php?id=7');
globalThis.M = {cfg:{sesskey:'secret', contextid:100, contextInstanceId:7, courseId:3}};
globalThis[Symbol.for('test')] = () => true;
const link = url => ({textContent:'file', getAttribute:() => url, closest:() => null});
let links = [link('/pluginfile.php/100/mod_assign/introattachment/0/brief.pdf')];
const region = {textContent:'description', outerHTML:'<div>description</div>', closest:() => null,
  querySelectorAll:() => links};
globalThis.document = {body:{id:'page-mod-assign-view', classList:{contains:() => false}},
  querySelectorAll:s => s.startsWith('#activity-information') ? [region] : []};
let calls = 0, bytes = new TextEncoder().encode('%PDF-synthetic');
globalThis.fetch = async (url, options) => {
  calls++;
  if (options.redirect !== 'error' || options.credentials !== 'same-origin') throw Error('unsafe fetch');
  const response = new Response(bytes, {headers:{'Content-Type':'application/pdf'}});
  Object.defineProperty(response, 'url', {value:url});
  return response;
};
const args = {origin, localSession:'test', courses:[3], assignments:[7], announcementId:null,
  assignmentId:7, assignmentCourseId:3, attachmentPdf:true};
if ((await readRenderedContent({...args, assignmentCourseId:4})).data.status !== 'assignment_context_not_verified' || calls) throw Error('bad course');
let result = await readRenderedContent(args);
if (result.data.status !== 'attachment_pdf' || calls !== 1) throw Error('valid file not read');
links.push(link('/pluginfile.php/100/mod_assign/introattachment/0/other.pdf'));
if ((await readRenderedContent(args)).data.status !== 'ambiguous_pdf' || calls !== 1) throw Error('ambiguous file read');
links = [link('/pluginfile.php/101/mod_assign/introattachment/0/other.pdf')];
if ((await readRenderedContent(args)).data.status !== 'attachment_not_observed' || calls !== 1) throw Error('wrong context read');
links = [link('/pluginfile.php/100/mod_assign/introattachment/0/brief.pdf'),
         link('/pluginfile.php/100/mod_assign/introattachment/0/file.unknown')];
globalThis.fetch = async (url, options) => {
  calls++;
  if (options.method !== 'HEAD' || options.redirect !== 'error') throw Error('unsafe metadata request');
  const response = new Response(null, {headers:{'Content-Type':'application/octet-stream'}});
  Object.defineProperty(response, 'url', {value:url});
  return response;
};
const metadata = await readRenderedContent({...args, attachmentPdf:false, attachmentProbe:true});
if (metadata.data.status !== 'attachment_metadata' || metadata.data.type_group !== 'binary' || calls !== 2) throw Error('metadata not classified');
globalThis.fetch = async (url, options) => {
  if (options.method !== 'GET' || options.headers.Range !== 'bytes=0-4095' || options.redirect !== 'error') throw Error('unsafe range request');
  const response = new Response(new Uint8Array([0x50,0x4b,3,4]), {status:206, headers:{'Content-Range':'bytes 0-3/4'}});
  Object.defineProperty(response, 'url', {value:url}); return response;
};
const signature = await readRenderedContent({...args, attachmentPdf:false, attachmentProbe:true, attachmentProbeBytes:true});
if (signature.data.status !== 'attachment_signature' || signature.data.type_group !== 'zip_container') throw Error('signature not classified');
globalThis.fetch = async url => { const response = new Response('ignored range'); Object.defineProperty(response, 'url', {value:url}); return response; };
if ((await readRenderedContent({...args, attachmentPdf:false, attachmentProbe:true, attachmentProbeBytes:true})).data.status !== 'attachment_range_unavailable') throw Error('unbounded response accepted');
globalThis.fetch = async url => { const response = new Response('synthetic text'); Object.defineProperty(response, 'url', {value:url}); return response; };
const otherText = await readRenderedContent({...args, attachmentPdf:false, attachmentText:true});
if (otherText.data.status !== 'attachment_text' || otherText.data.text !== 'synthetic text') throw Error('text not captured');
globalThis.fetch = async url => { const response = new Response('<!DOCTYPE html><html>login</html>'); Object.defineProperty(response, 'url', {value:url}); return response; };
if ((await readRenderedContent({...args, attachmentPdf:false, attachmentText:true})).data.status !== 'attachment_type_rejected') throw Error('html accepted as text');
globalThis.fetch = async url => { const response = new Response('<form>login</form>', {headers:{'Content-Type':'text/html; charset=utf-8'}}); Object.defineProperty(response, 'url', {value:url}); return response; };
if ((await readRenderedContent({...args, attachmentPdf:false, attachmentText:true})).data.status !== 'attachment_type_rejected') throw Error('HTML MIME accepted as text');
links = [link('/pluginfile.php/100/mod_assign/introattachment/0/brief.pdf')];
bytes = new Uint8Array(2097153);
globalThis.fetch = async url => { const response = new Response(bytes, {headers:{'Content-Type':'application/pdf'}}); Object.defineProperty(response, 'url', {value:url}); return response; };
if ((await readRenderedContent(args)).data.status !== 'attachment_over_limit') throw Error('limit not enforced');
"""
    result = subprocess.run([node, "--input-type=module"], input=script, text=True, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
