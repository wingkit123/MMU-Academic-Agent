import json
from pathlib import Path
import shutil
import subprocess

import pytest

from mmu_agent.rendered_content import _project


def test_assignment_description_cache_only_saves_the_observed_main_page(monkeypatch):
    pytest.importorskip("scrapling")
    records = []
    def save(account, ident, record, *, kind):
        records.append((account, ident, record, kind))
        return "saved"
    monkeypatch.setattr("mmu_agent.rendered_content.save_cached", save)
    raw = {"status": "assignment_page", "id": 7,
           "description": {"status": "observed", "html": "<div>Synthetic instruction</div>"},
           "rubric": {"status": "not_observed"}}
    receipt = _project(raw, local_content=False, observed_at=123, cache_account="8")
    assert receipt["cache_status"] == "saved" and "Synthetic instruction" not in json.dumps(receipt)
    assert records[0][3] == "description" and records[0][2]["text"] == "Synthetic instruction"
    raw["instruction_page"] = True
    assert _project(raw, local_content=False, observed_at=123, cache_account="8")["cache_status"] == "description_not_observed"
    assert len(records) == 1


def test_recent_news_tracks_observed_titles_without_exposing_ids_or_titles(monkeypatch):
    def track(account, observations, *, observed_at):
        assert (account, observed_at, observations) == ("8", 1234, {"forum-title:25": "Synthetic title"})
        return {"forum-title:25": "confirmed_changed"}

    monkeypatch.setattr("mmu_agent.rendered_content.track_observations", track)
    raw = {"status": "recent_news_block", "items": [{"id": 25, "title": "Synthetic title"}],
           "item_limit_reached": False}
    redacted = _project(raw, local_content=False, observed_at=1234, tracking_account="8")
    assert redacted["content_changes"] == {"visible_title_counts": {"confirmed_changed": 1}}
    assert "Synthetic title" not in json.dumps(redacted)
    assert "discussion:25" not in json.dumps(redacted)
    local = _project(raw, local_content=True, observed_at=1234, tracking_account="8")
    assert local["records"][0]["title_change"] == "confirmed_changed"


def test_rendered_rubric_projects_definitions_and_scores_only_with_local_opt_in(monkeypatch):
    pytest.importorskip("scrapling")
    raw = {"status": "assignment_page", "id": 7, "description": {"status": "not_observed"},
           "rubric": {"status": "observed", "html": """
        <div><table class="criteria"><tr class="criterion">
        <td class="description">Analysis</td><td class="levels"><table><tr><td class="level">
        <div class="definition">Justifies the conclusion</div><span class="scorevalue">5</span>
        </td></tr></table></td></tr></table></div>
    """}}
    receipt = _project(raw, local_content=False, observed_at=1)
    assert receipt["rubric_status"] == "parsed"
    assert receipt["rubric_criteria"] == 1
    assert "Analysis" not in json.dumps(receipt)
    record = _project(raw, local_content=True, observed_at=1)["record"]
    assert record["source_id"] == "moodle:assign:cm:7"
    assert record["rubric_criteria"][0]["levels"] == [
        {"definition": "Justifies the conclusion", "score_display": "5"},
    ]
    raw["rubric"]["html"] = raw["rubric"]["html"].replace('<span class="scorevalue">5</span>', '')
    def track(account, observations, *, observed_at):
        assert observations == {}
        return {}

    monkeypatch.setattr("mmu_agent.rendered_content.track_observations", track)
    receipt = _project(raw, local_content=True, observed_at=2, tracking_account="8")
    assert receipt["rubric_status"] == "parsed_with_unobserved_scores"
    assert receipt["rubric_scores_unobserved"] == 1
    assert receipt["record"]["rubric_criteria"][0]["levels"][0]["score_display"] is None


def test_announcement_endpoint_requires_a_rendered_link_and_checks_forum_identity():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js unavailable")
    uri = (Path(__file__).resolve().parents[1] / "mmu_agent/ego_rendered_content.mjs").as_uri()
    script = f"import {{readRenderedContent}} from {json.dumps(uri)};\n" + """
const origin = 'https://local.example';
globalThis.location = new URL(origin + '/course/view.php?id=7');
globalThis.M = {cfg:{sesskey:'session-key'}};
globalThis[Symbol.for('test-session')] = () => true;
const link = (value) => ({textContent:'Synthetic title', getAttribute:() => value, closest:() => null});
const block = {closest:() => null, querySelectorAll:selector => selector.startsWith('li')
  ? [link('https://outside.example/mod/forum/discuss.php?d=99'), link('/mod/forum/discuss.php?d=25')]
  : [link('/mod/forum/view.php?f=10')]};
globalThis.document = {body:{classList:{contains:() => false}}, querySelectorAll:() => [block]};
let calls = 0;
let responseData = {courseid:7, forumid:11, posts:[]};
globalThis.fetch = async (url, options) => {
  calls += 1;
  if (url.origin !== origin || options.redirect !== 'error' || JSON.parse(options.body)[0].args.discussionid !== 25) {
    throw new Error('Unexpected request');
  }
  return new Response(JSON.stringify([{error:false,data:responseData}]));
};
const args = {origin, localSession:'test-session', courses:[7], assignments:[]};
const excluded = await readRenderedContent({...args, announcementId:99});
if (excluded.data?.status !== 'announcement_not_observed' || calls !== 0) throw new Error('off-origin link accepted');
const wrongForum = await readRenderedContent({...args, announcementId:25});
if (wrongForum.data?.status !== 'announcement_invalid_response' || calls !== 1) throw new Error('wrong forum accepted');
const firstVisible = await readRenderedContent({...args, announcementId:'first_visible'});
if (firstVisible.data?.status !== 'announcement_invalid_response' || calls !== 2) throw new Error('first visible source not checked');
responseData = {courseid:7, forumid:10, posts:[{
  discussionid:25, hasparent:false, parentid:null, capabilities:{view:true},
  isdeleted:false, isprivatereply:false, message:'', timecreated:123, timemodified:456,
}]};
globalThis.document.createElement = name => name === 'template'
  ? {content:{appendChild:section => section}} : {textContent:''};
const matched = await readRenderedContent({...args, announcementId:'first_visible'});
if (matched.data?.status !== 'announcement_body' || matched.data.source_created_at !== 123 ||
    matched.data.source_modified_at !== 456 || calls !== 3) throw new Error('valid root provenance lost');
const emptyBlock = {...block, querySelectorAll:() => []};
globalThis.document.querySelectorAll = () => [emptyBlock];
const noEligible = await readRenderedContent({...args, announcementId:'first_visible'});
if (noEligible.data?.status !== 'announcement_not_observed' || calls !== 3) throw new Error('request made without an observed link');
globalThis.location = new URL(origin + '/mod/forum/view.php?id=20&page=1');
Object.assign(globalThis.M.cfg, {courseId:7, contextInstanceId:20, contextid:30});
globalThis.document.body = {id:'page-mod-forum-view', classList:{contains:name => name === 'forumtype-news'}};
const topic = {textContent:'Synthetic…', closest:() => null,
  getAttribute:name => name === 'title' ? 'Synthetic full title' : '/mod/forum/discuss.php?d=25'};
const row = {dataset:{forumid:'10', discussionid:'25'}, closest:() => null, querySelectorAll:() => [topic]};
const list = {dataset:{cmid:'20', contextid:'30'}, closest:() => null, querySelectorAll:() => [row]};
globalThis.document.querySelectorAll = () => [list];
const pageList = await readRenderedContent({...args, announcementId:null});
if (pageList.data?.status !== 'news_forum_page' || pageList.data.items[0]?.title !== 'Synthetic full title' || calls !== 3) {
  throw new Error('news listing was not read from the rendered forum');
}
const pagePost = await readRenderedContent({...args, announcementId:'first_visible'});
if (pagePost.data?.list_source !== 'news_forum_page' || calls !== 4) throw new Error('news listing root post not verified');
row.dataset.discussionid = '26';
const mismatched = await readRenderedContent({...args, announcementId:25});
if (mismatched.data?.status !== 'announcement_not_observed' || calls !== 4) throw new Error('mismatched row link fetched');
const wrongCourse = await readRenderedContent({...args, courses:[8], announcementId:'first_visible'});
if (wrongCourse.data?.status !== 'news_forum_not_verified' || calls !== 4) throw new Error('unscoped news forum read');
globalThis.location = new URL(origin + '/mod/forum/discuss.php?d=25');
globalThis.document.body = {id:'page-mod-forum-discuss', classList:{contains:() => false}};
const root = {closest:() => null, dataset:{postId:'101'}, parentElement:{id:'p101'}, querySelectorAll:selector =>
  [selector.endsWith('#post-content-101') ? {textContent:''} : {textContent:'Synthetic title', closest:() => null}]};
globalThis.document.querySelectorAll = () => [root];
const noListing = await readRenderedContent({...args, announcementId:25});
if (noListing.data?.status !== 'announcement_listing_evidence_required') throw new Error('unknown discussion accepted');
const proven = {...args, announcementId:25, announcementTitleObserved:true};
const rendered = await readRenderedContent(proven);
if (rendered.data?.list_source !== 'rendered_discussion' || rendered.data?.item.id !== 25 || calls !== 4) {
  throw new Error('rendered first post not isolated from transport');
}
globalThis.location = new URL(origin + '/mod/forum/discuss.php?d=25&parent=102');
const replyPage = await readRenderedContent(proven);
if (replyPage.data?.status !== 'exact_announcement_page_required' || calls !== 4) throw new Error('reply page accepted');
"""
    process = subprocess.run([node, "--input-type=module"], input=script, text=True, capture_output=True, timeout=15)
    assert process.returncode == 0, process.stderr


def test_open_submission_instruction_header_scopes_attachment_references():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js unavailable")
    uri = (Path(__file__).resolve().parents[1] / "mmu_agent/ego_rendered_content.mjs").as_uri()
    script = f"import {{readRenderedContent}} from {json.dumps(uri)};\n" + """
const origin = 'https://local.example';
const page = origin + '/mod/assign/view.php?id=7&action=editsubmission';
globalThis.location = new URL(page);
globalThis.M = {cfg:{sesskey:'session-key', contextid:100, contextInstanceId:7}};
globalThis[Symbol.for('test-session')] = () => true;
globalThis.fetch = () => { throw new Error('Unexpected request'); };
const link = (url, hidden = false) => ({
  textContent:'Assignment brief', getAttribute:() => url, closest:() => hidden ? {} : null,
});
const hiddenContent = {closest:() => null, style:{display:'none'}};
const region = {textContent:'Visible description and hidden text', outerHTML:'<div id="intro"></div>',
  closest:() => null, querySelectorAll:selector => selector === '*' ? [hiddenContent] : [
  link('/pluginfile.php/100/mod_assign/activityattachment/0/brief.pdf?forcedownload=1'),
  link('/pluginfile.php?file=%2F100%2Fmod_assign%2Fintroattachment%2F0%2Fmarking%20guide.pdf&forcedownload=1'),
  link('/pluginfile.php?file=/100/mod_assign/introattachment/0/a.pdf&file=/101/mod_assign/introattachment/0/b.pdf'),
  link('/pluginfile.php?file=/100/mod_assign/introattachment/0/../private.pdf'),
  link('/pluginfile.php?file=/100/mod_assign/introattachment/0/item.pdf&token=secret'),
  link('/pluginfile.php/101/mod_assign/activityattachment/0/other.pdf'),
  link('/pluginfile.php/100/mod_assign/activityattachment/0/secret.pdf?token=secret'),
  link('/pluginfile.php/100/mod_assign/introattachment/0/hidden.pdf', true),
  {...link('/pluginfile.php/100/mod_assign/introattachment/0/styled-hidden.pdf'),
    parentElement:{style:{display:'none'}}},
  {...link('/pluginfile.php/100/mod_assign/introattachment/0/theme-hidden.pdf'),
    isConnected:true, computed:{visibility:'hidden'}},
  link('https://elsewhere.example/pluginfile.php/100/mod_assign/introattachment/0/outside.pdf'),
]};
region.cloneNode = () => {
  let removed = false;
  const child = {remove:() => { removed = true; }};
  return {attributes:[], querySelectorAll:() => removed ? [] : [child],
    get textContent() { return removed ? 'Visible description' : 'Visible description and hidden text'; },
    get outerHTML() { return '<div>' + this.textContent + '</div>'; }};
};
globalThis.getComputedStyle = node => node.computed || {};
globalThis.NodeFilter = {SHOW_COMMENT:128};
globalThis.document = {
  body:{id:'page-mod-assign-view', classList:{contains:() => false}},
  createTreeWalker:() => ({nextNode:() => false}),
  querySelectorAll:(selector) => {
    if (selector === '[data-for="page-activity-header"] #intro.activity-description') return [region];
    if (selector.startsWith('section.block_news_items')) return [];
    throw new Error('Read outside the activity header');
  },
};
const args = {origin, localSession:'test-session', courses:[], assignments:[7], announcementId:null};
const mismatched = await readRenderedContent({...args, assignments:[7, 8], assignmentId:8});
if (mismatched.data.status !== 'target_assignment_page_not_open') throw new Error('Wrong assignment accepted');
const output = (await readRenderedContent({...args, assignmentId:7})).data;
if (!output.instruction_page || output.attachments.links.length !== 2) throw new Error('Incorrect attachment scope');
if (!output.attachments.links[0].source_url.endsWith('/0/brief.pdf')) throw new Error('Incorrect attachment URL');
const queryFile = new URL(output.attachments.links[1].source_url);
if (queryFile.pathname !== '/pluginfile.php' || queryFile.searchParams.get('file') !==
    '/100/mod_assign/introattachment/0/marking guide.pdf' || queryFile.searchParams.has('forcedownload')) {
  throw new Error('Invalid query-form attachment provenance');
}
if (output.description.html !== '<div>Visible description</div>') throw new Error('Hidden description retained');
globalThis.location = new URL(page + '&begin=1');
if ((await readRenderedContent(args)).data.status !== 'no_supported_page') throw new Error('Unsupported query accepted');
globalThis.location = new URL(origin + '/mod/page/view.php?id=11');
globalThis.document.body.id = 'page-mod-page-view';
Object.assign(globalThis.M.cfg, {courseId:9, contextInstanceId:11});
globalThis.document.querySelectorAll = (selector) => {
  if (selector !== '#region-main .generalbox.center.clearfix') throw new Error('Read outside the course Page body');
  return [region];
};
const pageArgs = {...args, courses:[9], coursePage:{id:11, courseId:9}};
const coursePage = (await readRenderedContent(pageArgs)).data;
if (coursePage.status !== 'course_page' || coursePage.body.html !== '<div>Visible description</div>') {
  throw new Error('Course Page body not isolated');
}
globalThis.M.cfg.courseId = 8;
if ((await readRenderedContent(pageArgs)).data.status !== 'course_page_context_not_verified') {
  throw new Error('Wrong Page course accepted');
}
console.log(JSON.stringify({output, coursePage}));
"""
    process = subprocess.run([node, "--input-type=module"], input=script, text=True, capture_output=True, timeout=15)
    assert process.returncode == 0, process.stderr
    fixture = json.loads(process.stdout)
    raw = fixture["output"]
    redacted = _project(raw, local_content=False, observed_at=1)
    assert redacted["attachment_links_observed"] == 2
    assert "brief" not in json.dumps(redacted)
    receipt = _project(raw, local_content=True, observed_at=1)
    assert receipt["coverage"] == "rendered_assignment_instruction_header"
    assert receipt["record"]["source_url"].endswith("/mod/assign/view.php?id=7&action=editsubmission")
    assert receipt["record"]["attachments"][0]["label"] == "Assignment brief"
    page = _project(fixture["coursePage"], local_content=True, observed_at=1)
    assert page["record"]["source_url"].endswith("/mod/page/view.php?id=11")
    assert page["record"]["source_id"] == "moodle:material:cm:11"
    assert page["record"]["body_markdown"] == "Visible description"
    assert "record" not in _project(fixture["coursePage"], local_content=False, observed_at=1)
