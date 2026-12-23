// Node-run cases for mmu_agent/outlook_meeting_links.mjs using a tiny fake DOM (no browser, no network).
import assert from "node:assert/strict";
import {
  buildInboxItemUrl,
  classifyReadEvidence,
  collectReadingPaneState,
  enrichMeetingLinks,
  isUnreadMeetingCandidate,
  normalizeMeetingUrl,
  pickMeetingUrl,
  resolveCapture,
  resolveScanConfig,
  scanReadCandidates,
  selectMeetingCandidates,
  selectReadCandidates,
} from "../mmu_agent/outlook_meeting_links.mjs";

const ORIGIN = "https://outlook.office.com";
const ALLOWED = ["https://outlook.office.com", "https://outlook.cloud.microsoft", "https://outlook.office365.com"];
const TEAMS = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_abc%40thread.v2/0?context=%7b%22Tid%22%3a%22t1%22%7d";
const MEET = "https://meet.google.com/abc-defg-hij";
const CONV_READ = "AAQkADReadConv0001=";
const CONV_MISMATCH = "AAQkADMismatch0002=";
const CONV_TWO_BODIES = "AAQkADTwoBodies003=";
const CONV_UNREAD = "AAQkADUnreadConv04=";
const CONV_UNKNOWN = "AAQkADUnknownEv005=";
const CONV_SELECTED = "AAQkADSelected0006=";
const passed = [];

// ---------- minimal fake DOM ----------
class El {
  constructor(attrs = {}, children = [], tag = "div") {
    this.attrs = attrs;
    this.tag = tag;
    this.children = children;
    this.parent = null;
    for (const c of children) c.parent = this;
  }
  getAttribute(name) {
    return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null;
  }
  contains(other) {
    for (let p = other; p; p = p.parent) if (p === this) return true;
    return false;
  }
  *walk() {
    for (const c of this.children) {
      yield c;
      yield* c.walk();
    }
  }
  querySelectorAll(selector) {
    return [...this.walk()].filter((el) => matches(el, selector));
  }
}

function matches(el, selector) {
  const m = selector.match(/^([a-z]*)((?:\[[^\]]+\])*)$/);
  if (!m) throw new Error("unsupported selector " + selector);
  if (m[1] && el.tag !== m[1]) return false;
  for (const part of m[2].match(/\[[^\]]+\]/g) || []) {
    const am = part.match(/^\[([a-z-]+)(?:(\^?=)"([^"]*)")?\]$/);
    const value = el.getAttribute(am[1]);
    if (value == null) return false;
    if (am[2] === "=" && value !== am[3]) return false;
    if (am[2] === "^=" && !value.startsWith(am[3])) return false;
  }
  return true;
}

const a = (href, text, extra = {}) => new El({ href, ...extra, text }, [], "a");
const body = (n, anchors) => new El({ id: `UniqueMessageBody_${n}` }, anchors);
const option = (convid, selected) => new El({ role: "option", "data-convid": convid, "aria-selected": selected ? "true" : "false" });

function paneDom({ selectedConv, bodies }) {
  return new El({}, [
    new El({ role: "listbox" }, [option("AAQkADOtherRow9999=", false), option(selectedConv, true)]),
    new El({ role: "main" }, bodies),
  ]);
}

// Synthetic message body: link text hides the URL; an untrusted look-alike comes first.
const hiddenTeamsBody = () =>
  body(1, [
    a("https://evil.example/teams.microsoft.com/l/meetup-join/x", "Join Microsoft Teams Meeting"),
    a("javascript:alert(1)", "Click here"),
    a(TEAMS, "Click here to join the meeting"),
  ]);

function runInDom(dom, url, fn, arg) {
  const prevDoc = globalThis.document;
  const prevLoc = globalThis.location;
  globalThis.document = { querySelectorAll: (s) => dom.querySelectorAll(s) };
  globalThis.location = { href: url, origin: new URL(url).origin };
  try {
    return fn(arg);
  } finally {
    globalThis.document = prevDoc;
    globalThis.location = prevLoc;
  }
}

function fakeContext(routes, { landOn = null } = {}) {
  const log = { newPage: 0, gotos: [], closed: 0, clicks: 0 };
  const context = {
    async newPage() {
      log.newPage += 1;
      let current = "about:blank";
      return {
        async goto(target) {
          log.gotos.push(target);
          current = landOn ? landOn(target) : target;
        },
        async url() {
          return current;
        },
        async waitForSelector() {},
        async click() {
          log.clicks += 1;
        },
        async evaluate(fn, arg) {
          const dom = routes[current] || new El({}, []);
          return runInDom(dom, current, fn, arg);
        },
        async close() {
          log.closed += 1;
        },
      };
    },
  };
  return { context, log };
}

const itemUrl = (conv) => `${ORIGIN}/mail/inbox/id/${encodeURIComponent(conv)}`;

function row(conv, { evidence = "read", isRead = true, subject = "TCP1101 Replacement Class", preview = "Join via the link below.", sender = "lecturer@mmu.edu.my" } = {}) {
  return {
    _convid: conv,
    _read_evidence: evidence,
    message_id: conv,
    subject,
    preview,
    sender_email: sender,
    is_read: isRead,
  };
}

// ---------- cases ----------
{
  assert.equal(normalizeMeetingUrl(TEAMS), TEAMS);
  assert.equal(normalizeMeetingUrl(MEET), MEET);
  assert.equal(normalizeMeetingUrl("https://mmu.zoom.us/j/123456789?pwd=abc"), "https://mmu.zoom.us/j/123456789?pwd=abc");
  assert.equal(normalizeMeetingUrl("https://EBWISE.mmu.edu.my/mod/page/view.php?id=173411"), "https://ebwise.mmu.edu.my/mod/page/view.php?id=173411");
  assert.equal(normalizeMeetingUrl("https://meet.google.com/abc-defg-hij#frag"), MEET);
  for (const bad of [
    "http://teams.microsoft.com/l/meetup-join/x",
    "https://teams.microsoft.com/",
    "https://teams.microsoft.com.evil.example/l/meetup-join/x",
    "https://evil.example/teams.microsoft.com/l/x",
    "https://user:pw@teams.microsoft.com/l/x",
    "https://teams.microsoft.com:8443/l/x",
    "https://notzoom.us/j/1",
    "https://ebwise.mmu.edu.my/mod/forum/discuss.php?d=1",
    "https://ebwise.mmu.edu.my/mod/page/view.php?id=abc",
    "javascript:alert(1)",
    "https://teams.microsoft.com/l/x\"onmouseover=1",
    "",
    null,
  ]) {
    assert.equal(normalizeMeetingUrl(bad), null, String(bad));
  }
  passed.push("normalize");
}

{
  const wrapped = `https://apc01.safelinks.protection.outlook.com/?url=${encodeURIComponent(TEAMS)}&data=x`;
  assert.equal(pickMeetingUrl(["https://evil.example/x", wrapped]), TEAMS);
  const wrappedEvil = `https://apc01.safelinks.protection.outlook.com/?url=${encodeURIComponent("https://evil.example/")}`;
  assert.equal(pickMeetingUrl([wrappedEvil, "https://evil.safelinks.protection.outlook.com.evil.example/?url=" + encodeURIComponent(TEAMS)]), null);
  passed.push("pick_and_safelinks");
}

{
  assert.equal(classifyReadEvidence({ ariaLabel: "Lecturer TCP1101 Replacement", actionLabels: ["Delete", "Mark as unread", "Flag this message"] }), "read");
  assert.equal(classifyReadEvidence({ ariaLabel: "讲师 TCP1101 补课", actionLabels: ["删除", "标记为未读"] }), "read");
  assert.equal(classifyReadEvidence({ ariaLabel: "Unread Lecturer TCP1101", actionLabels: ["Mark as unread"] }), "unread");
  assert.equal(classifyReadEvidence({ ariaLabel: "未读 讲师", actionLabels: ["标记为未读"] }), "unread");
  assert.equal(classifyReadEvidence({ ariaLabel: "Lecturer", actionLabels: ["Mark as read"] }), "unread");
  assert.equal(classifyReadEvidence({ ariaLabel: "Lecturer", actionLabels: ["标记为已读"] }), "unread");
  assert.equal(classifyReadEvidence({ ariaLabel: "Lecturer", actionLabels: ["Mark as unread"], unreadFlag: true }), "unread");
  assert.equal(classifyReadEvidence({ ariaLabel: "Lecturer", actionLabels: ["Delete"] }), "unknown");
  assert.equal(classifyReadEvidence({}), "unknown");
  passed.push("read_evidence");
}

{
  const rows = [
    row(CONV_UNREAD, { evidence: "unread", isRead: false }),
    row(CONV_UNKNOWN, { evidence: "unknown" }),
    row("bad id with spaces"),
    row("AAQkADPromoRow0007=", { subject: "Weekend sale", preview: "50% off", sender: "promo@shop.example" }),
    row("AAQkADPreviewUrl08=", { preview: "Join https://teams.microsoft.com/l/meetup-join/abc" }),
    row(CONV_SELECTED),
    row(CONV_READ),
    row(CONV_MISMATCH),
    row(CONV_TWO_BODIES),
  ];
  assert.deepEqual(selectReadCandidates(rows, { limit: 5, exclude: [CONV_SELECTED] }), [CONV_READ, CONV_MISMATCH, CONV_TWO_BODIES]);
  assert.deepEqual(selectReadCandidates(rows, { limit: 1, exclude: [CONV_SELECTED] }), [CONV_READ]);
  assert.deepEqual(selectReadCandidates(rows, { limit: 0 }), []);
  passed.push("select_candidates");
}

{
  assert.equal(buildInboxItemUrl(ORIGIN, CONV_READ, ALLOWED), itemUrl(CONV_READ));
  assert.ok(buildInboxItemUrl(ORIGIN, "AAQk/AD+x==abcd", ALLOWED).startsWith(`${ORIGIN}/mail/inbox/id/AAQk%2FAD%2Bx%3D%3Dabcd`));
  assert.equal(buildInboxItemUrl("https://evil.example", CONV_READ, ALLOWED), null);
  assert.equal(buildInboxItemUrl(ORIGIN, "../../evil", ALLOWED), null);
  assert.equal(buildInboxItemUrl(ORIGIN, "AAQkAD?x=1#frag", ALLOWED), null);
  passed.push("inbox_url");
}

{
  const state = runInDom(paneDom({ selectedConv: CONV_READ, bodies: [hiddenTeamsBody()] }), itemUrl(CONV_READ), collectReadingPaneState, 50);
  assert.equal(state.selectedCount, 1);
  assert.equal(state.bodyCount, 1);
  assert.deepEqual(resolveCapture(state, CONV_READ), { ok: true, meetingUrl: TEAMS });
  assert.equal(resolveCapture(state, CONV_MISMATCH).reason, "convid_mismatch");
  const two = runInDom(paneDom({ selectedConv: CONV_READ, bodies: [hiddenTeamsBody(), body(2, [a(MEET, "join")])] }), ORIGIN, collectReadingPaneState, 50);
  assert.equal(two.hrefs.length, 0);
  assert.equal(resolveCapture(two, CONV_READ).reason, "body_ambiguous");
  passed.push("capture_hidden_anchor");
}

{
  const routes = {
    [itemUrl(CONV_READ)]: paneDom({ selectedConv: CONV_READ, bodies: [hiddenTeamsBody()] }),
    [itemUrl(CONV_MISMATCH)]: paneDom({ selectedConv: "AAQkADSomethingElse=", bodies: [body(1, [a(MEET, "join")])] }),
    [itemUrl(CONV_TWO_BODIES)]: paneDom({ selectedConv: CONV_TWO_BODIES, bodies: [body(1, [a(MEET, "x")]), body(2, [a(TEAMS, "y")])] }),
  };
  const { context, log } = fakeContext(routes);
  const { found, stats } = await scanReadCandidates({
    context,
    origin: ORIGIN,
    allowedOrigins: ALLOWED,
    convIds: [CONV_READ, CONV_MISMATCH, CONV_TWO_BODIES],
  });
  assert.deepEqual([...found], [[CONV_READ, TEAMS]]);
  assert.equal(stats.found, 1);
  assert.equal(stats.skipped, 2);
  assert.equal(log.newPage, 1);
  assert.equal(log.closed, 1);
  assert.equal(log.clicks, 0);
  assert.deepEqual(log.gotos, [itemUrl(CONV_READ), itemUrl(CONV_MISMATCH), itemUrl(CONV_TWO_BODIES)]);
  passed.push("scan_mismatch_and_ambiguous");
}

{
  const { context, log } = fakeContext({}, { landOn: () => "https://login.microsoftonline.com/common/oauth2/authorize" });
  const { found, stats } = await scanReadCandidates({ context, origin: ORIGIN, allowedOrigins: ALLOWED, convIds: [CONV_READ, CONV_MISMATCH] });
  assert.equal(found.size, 0);
  assert.equal(stats.aborted, "origin_changed");
  assert.equal(log.gotos.length, 1);
  assert.equal(log.closed, 1);
  passed.push("scan_origin_change_aborts");
}

{
  let t = 0;
  const clock = () => (t += 4000);
  const routes = { [itemUrl(CONV_READ)]: paneDom({ selectedConv: CONV_READ, bodies: [hiddenTeamsBody()] }) };
  const { context, log } = fakeContext(routes);
  const { stats } = await scanReadCandidates({ context, origin: ORIGIN, allowedOrigins: ALLOWED, convIds: [CONV_READ, CONV_MISMATCH, CONV_TWO_BODIES], budgetMs: 10000, clock });
  assert.equal(stats.aborted, "time_budget");
  assert.ok(log.gotos.length < 3);
  assert.equal(log.closed, 1);
  passed.push("scan_time_budget");
}

{
  const { context, log } = fakeContext({});
  const { stats } = await scanReadCandidates({ context, origin: "https://evil.example", allowedOrigins: ALLOWED, convIds: [CONV_READ] });
  assert.equal(stats.aborted, "origin_not_allowed");
  assert.equal(log.newPage, 0);
  passed.push("scan_rejects_foreign_origin");
}

{
  const failing = {
    async newPage() {
      return {
        async goto() {
          throw new Error("net::ERR");
        },
        async url() {
          return "about:blank";
        },
        async evaluate() {
          throw new Error("should not evaluate");
        },
        async close() {
          failing.closed = true;
        },
      };
    },
    closed: false,
  };
  const { found, stats } = await scanReadCandidates({ context: failing, origin: ORIGIN, allowedOrigins: ALLOWED, convIds: [CONV_READ] });
  assert.equal(found.size, 0);
  assert.equal(stats.skipped, 1);
  assert.equal(failing.closed, true);
  passed.push("scan_failure_degrades");
}

{
  const CONV_PROMO_UNREAD = "AAQkADPromoUnread11=";
  const CONV_UNREAD_NO_HINT = "AAQkADUnreadNoHint12=";
  const CONV_UNREAD_VISIBLE = "AAQkADUnreadVisUrl13=";
  const CONV_UNREAD_MIXED = "AAQkADUnreadMixed014=";
  const meetPane = (conv) => paneDom({ selectedConv: conv, bodies: [body(1, [a(MEET, "x")])] });
  const routes = {
    [itemUrl(CONV_READ)]: paneDom({ selectedConv: CONV_READ, bodies: [hiddenTeamsBody()] }),
    [itemUrl(CONV_UNREAD)]: meetPane(CONV_UNREAD),
    [itemUrl(CONV_UNKNOWN)]: meetPane(CONV_UNKNOWN),
    [itemUrl(CONV_PROMO_UNREAD)]: meetPane(CONV_PROMO_UNREAD),
    [itemUrl(CONV_UNREAD_NO_HINT)]: meetPane(CONV_UNREAD_NO_HINT),
    [itemUrl(CONV_UNREAD_VISIBLE)]: meetPane(CONV_UNREAD_VISIBLE),
    [itemUrl(CONV_UNREAD_MIXED)]: meetPane(CONV_UNREAD_MIXED),
  };
  const { context, log } = fakeContext(routes);
  const mainDom = paneDom({ selectedConv: CONV_SELECTED, bodies: [body(9, [a(MEET, "Join the class")])] });
  const mainPage = {
    async evaluate(fn, arg) {
      return runInDom(mainDom, `${ORIGIN}/mail/inbox`, fn, arg);
    },
    context: () => context,
  };
  const rows = [
    { ...row(CONV_SELECTED, { evidence: "unread", isRead: false }), _aria: "Unread x", _action_labels: [] },
    { ...row(CONV_UNREAD, { evidence: "unread", isRead: false }), _action_labels: ["Mark as read"] },
    row(CONV_UNKNOWN, { evidence: "unknown" }),
    row(CONV_READ),
    { ...row("AAQkADForgedUrl010="), meeting_url: "https://evil.example/x", _read_evidence: "unknown" },
    row(CONV_PROMO_UNREAD, { evidence: "unread", isRead: false, subject: "Weekend sale", preview: "Join our online session, 50% off", sender: "promo@shop.example" }),
    row(CONV_UNREAD_NO_HINT, { evidence: "unread", isRead: false, subject: "TCP1101 Assignment 2 marks", preview: "Marks are now on eBwise." }),
    row(CONV_UNREAD_VISIBLE, { evidence: "unread", isRead: false, subject: "TCP1101 Online class", preview: "Join teams.microsoft.com/l/meetup-join/abc today" }),
    row(CONV_UNREAD_MIXED, { evidence: "unread", isRead: true, subject: "TCP1101 Online class" }),
  ];
  const summary = await enrichMeetingLinks({ page: mainPage, rows, origin: ORIGIN, allowedOrigins: ALLOWED });
  assert.equal(rows[0].meeting_url, MEET); // selected message read from existing DOM, no navigation
  assert.equal(rows[1].meeting_url, MEET); // permitted unread meeting candidate opened
  assert.equal(rows[1].is_read, false); // list state as observed; never rewritten either way
  assert.equal(rows[2].meeting_url, undefined); // unknown read state never opened
  assert.equal(rows[3].meeting_url, TEAMS);
  assert.equal(rows[4].meeting_url, undefined); // untrusted value dropped
  assert.equal(rows[7].meeting_url, MEET); // a bare hostname does not supply a usable href
  for (const i of [5, 6, 8]) assert.equal(rows[i].meeting_url, undefined);
  // Unknown, unrelated, hint-less, inconsistent and selected rows are never navigated.
  assert.deepEqual(log.gotos, [itemUrl(CONV_UNREAD), itemUrl(CONV_UNREAD_VISIBLE), itemUrl(CONV_READ)]);
  assert.equal(log.newPage, 1);
  assert.equal(log.closed, 1);
  assert.equal(log.clicks, 0);
  assert.equal(summary.selected, 1);
  assert.equal(summary.found, 3);
  assert.equal(summary.unread_candidates, 2);
  assert.equal(summary.unread_opened, 2);
  assert.equal(summary.unread_found, 2);
  assert.equal(JSON.stringify(summary).includes("AAQk"), false); // counts only, no conversation IDs
  for (const r of rows) assert.deepEqual(Object.keys(r).filter((k) => k.startsWith("_")), []);
  passed.push("enrich_end_to_end");
}

{
  const unreadRow = (n, extra = {}) => row(`AAQkADUnreadHint0${n}=`, { evidence: "unread", isRead: false, subject: `TCP1101 Online class ${n}`, preview: "See you on Teams.", ...extra });
  const U = [1, 2, 3, 4].map((n) => `AAQkADUnreadHint0${n}=`);
  const R1 = "AAQkADReadHinted21=";
  const R2 = "AAQkADReadPlain022=";
  const rows = [
    row("AAQkADUnknownRow23=", { evidence: "unknown", isRead: false, subject: "TCP1101 Online class" }),
    row("AAQkADPromoUnrd24=", { evidence: "unread", isRead: false, subject: "Flash sale", preview: "Online session today", sender: "promo@shop.example" }),
    row(R2, { subject: "TCP1101 Assignment 2", preview: "Marks released." }),
    ...[1, 2, 3, 4].map((n) => unreadRow(n)),
    row(R1),
  ];
  assert.deepEqual(selectMeetingCandidates(rows, { limit: 5, maxUnread: 3 }), { convIds: [U[0], U[1], U[2], R1, R2], unread: [U[0], U[1], U[2]] });
  assert.deepEqual(selectMeetingCandidates(rows, { limit: 2, maxUnread: 3 }), { convIds: [U[0], U[1]], unread: [U[0], U[1]] });
  assert.deepEqual(selectMeetingCandidates(rows, { limit: 5, maxUnread: 3, exclude: [U[0]] }).unread, [U[1], U[2], U[3]]);
  assert.deepEqual(selectMeetingCandidates(rows, { limit: 5, includeUnread: false }), { convIds: [R1, R2], unread: [] });
  assert.deepEqual(selectMeetingCandidates(rows, { limit: 5, maxUnread: 0 }), { convIds: [R1, R2], unread: [] });
  assert.deepEqual(selectMeetingCandidates(rows, { limit: 0 }), { convIds: [], unread: [] });
  assert.deepEqual(selectReadCandidates(rows, { limit: 5 }), [R1, R2]); // read-only selection unchanged
  assert.equal(isUnreadMeetingCandidate(unreadRow(5, { subject: "TCP1101 线上补课" , preview: "" })), true);
  assert.equal(isUnreadMeetingCandidate(unreadRow(6, { subject: "TCP1101 Consultation slot", preview: "" })), true);
  assert.equal(isUnreadMeetingCandidate(unreadRow(7, { evidence: "unknown" })), false);
  assert.equal(isUnreadMeetingCandidate(unreadRow(8, { isRead: true })), false); // inconsistent evidence
  assert.equal(isUnreadMeetingCandidate(unreadRow(9, { subject: "TCP1101 Assignment 2", preview: "Marks released." })), false);
  assert.equal(isUnreadMeetingCandidate(unreadRow(9, { subject: "Online class sale", sender: "shop@example.com" })), false);
  assert.equal(isUnreadMeetingCandidate(unreadRow(1, { preview: "Join https://mmu.zoom.us/j/123" })), false);
  assert.equal(isUnreadMeetingCandidate(unreadRow(1, { preview: "Join meet.google.com/abc-defg-hij" })), true);
  assert.equal(isUnreadMeetingCandidate(unreadRow(1, { preview: "Join http://meet.google.com/abc-defg-hij" })), true);
  assert.equal(isUnreadMeetingCandidate(unreadRow(1, { preview: "Join https://meet.google.com.evil.example/x" })), true);
  assert.equal(isUnreadMeetingCandidate({ ...unreadRow(1), meeting_url: MEET }), false);
  assert.equal(isUnreadMeetingCandidate({ ...unreadRow(1), _convid: "bad id" }), false);
  passed.push("select_meeting_candidates");
}

{
  const rows = [row(CONV_UNREAD, { evidence: "unread", isRead: false, preview: `Join ${MEET}.` })];
  const fixture = enrichFixture({});
  const summary = await enrichMeetingLinks({ page: fixture.page, rows, origin: ORIGIN, allowedOrigins: ALLOWED });
  assert.equal(rows[0].meeting_url, MEET);
  assert.equal(summary.unread_opened, 0);
  assert.deepEqual(fixture.log.gotos, []);
  passed.push("visible_approved_url");
}

{
  assert.equal(resolveScanConfig({}).includeUnread, true);
  assert.equal(resolveScanConfig({}).maxUnread, 3);
  assert.equal(resolveScanConfig({ maxUnread: 99 }).maxUnread, 5);
  assert.equal(resolveScanConfig({ maxCandidates: 2, maxUnread: 5 }).maxUnread, 2);
  assert.equal(resolveScanConfig({ maxCandidates: 99 }).maxCandidates, 10);
  assert.equal(resolveScanConfig({ maxUnread: -4 }).maxUnread, 0);
  assert.equal(resolveScanConfig({ includeUnread: false }).includeUnread, false);
  passed.push("scan_config_bounds");
}

function enrichFixture(routes, opts = {}) {
  const { context, log } = fakeContext(routes, opts);
  const mainDom = paneDom({ selectedConv: "AAQkADNoSuchRow99=", bodies: [body(9, [])] });
  const page = { evaluate: async (fn, arg) => runInDom(mainDom, `${ORIGIN}/mail/inbox`, fn, arg), context: () => context };
  return { page, log };
}

{
  const unreadIds = [1, 2, 3, 4, 5, 6].map((n) => `AAQkADBoundUnrd${n}0=`);
  const readIds = [1, 2, 3].map((n) => `AAQkADBoundRead${n}0=`);
  // Fresh rows per run: enrichMeetingLinks strips internal fields in place.
  const makeRows = () => [
    ...unreadIds.map((id, i) => row(id, { evidence: "unread", isRead: false, subject: `TCP1101 Replacement lecture ${i + 1}` })),
    ...readIds.map((id, i) => row(id, { subject: `TCP1101 Tutorial ${i + 1}` })),
  ];
  const routes = Object.fromEntries([...unreadIds, ...readIds].map((id) => [itemUrl(id), paneDom({ selectedConv: id, bodies: [body(1, [a(MEET, "x")])] })]));

  const rows = makeRows();
  const first = enrichFixture(routes);
  const summary = await enrichMeetingLinks({ page: first.page, rows, origin: ORIGIN, allowedOrigins: ALLOWED });
  assert.deepEqual(first.log.gotos, [...unreadIds.slice(0, 3), ...readIds.slice(0, 2)].map(itemUrl));
  assert.equal(summary.candidates, 5);
  assert.equal(summary.unread_candidates, 3);
  assert.equal(summary.unread_opened, 3);
  assert.equal(summary.found, 5);
  assert.equal(rows.filter((r) => r.meeting_url).length, 5);
  assert.equal(first.log.newPage, 1);
  assert.equal(first.log.closed, 1);

  const second = enrichFixture(routes);
  const off = await enrichMeetingLinks({ page: second.page, rows: makeRows(), origin: ORIGIN, allowedOrigins: ALLOWED, scanConfig: { includeUnread: false, maxCandidates: 10 } });
  assert.deepEqual(second.log.gotos, readIds.map(itemUrl));
  assert.equal(off.unread_opened, 0);

  const third = enrichFixture(routes);
  await enrichMeetingLinks({ page: third.page, rows: makeRows(), origin: ORIGIN, allowedOrigins: ALLOWED, scanConfig: { maxCandidates: 10, maxUnread: 99 } });
  assert.equal(third.log.gotos.filter((g) => g.includes("BoundUnrd")).length, 5); // hard cap on unread opens
  assert.ok(third.log.gotos.length <= 10);
  passed.push("enrich_unread_bounds");
}

{
  const conv = "AAQkADUnreadExtLink1=";
  const makeRows = () => [row(conv, { evidence: "unread", isRead: false, subject: "TCP1101 Online class", preview: "Click here to join." })];
  const routes = { [itemUrl(conv)]: paneDom({ selectedConv: conv, bodies: [hiddenTeamsBody()] }) };

  const rows = makeRows();
  const ok = enrichFixture(routes);
  const summary = await enrichMeetingLinks({ page: ok.page, rows, origin: ORIGIN, allowedOrigins: ALLOWED });
  assert.equal(rows[0].meeting_url, TEAMS);
  assert.deepEqual(ok.log.gotos, [itemUrl(conv)]); // body links (evil.example, javascript:, Teams) never followed
  assert.ok(ok.log.gotos.every((g) => g.startsWith(`${ORIGIN}/mail/inbox/id/`)));
  assert.equal(ok.log.clicks, 0);
  assert.equal(summary.unread_opened, 1);

  const rows2 = makeRows();
  const redirected = enrichFixture({}, { landOn: () => "https://evil.example/phish" });
  const res = await enrichMeetingLinks({ page: redirected.page, rows: rows2, origin: ORIGIN, allowedOrigins: ALLOWED });
  assert.equal(res.aborted, "origin_changed");
  assert.equal(rows2[0].meeting_url, undefined);
  assert.deepEqual(redirected.log.gotos, [itemUrl(conv)]);
  assert.equal(redirected.log.closed, 1);

  const foreign = enrichFixture(routes);
  const res3 = await enrichMeetingLinks({ page: foreign.page, rows: makeRows(), origin: "https://evil.example", allowedOrigins: ALLOWED });
  assert.equal(res3.aborted, "origin_not_allowed");
  assert.equal(foreign.log.newPage, 0);
  assert.equal(foreign.log.gotos.length, 0);
  passed.push("unread_no_external_navigation");
}

{
  const rows = [row(CONV_READ)];
  const broken = { evaluate: async () => { throw new Error("boom"); }, context: () => { throw new Error("boom"); } };
  const summary = await enrichMeetingLinks({ page: broken, rows, origin: ORIGIN, allowedOrigins: ALLOWED });
  assert.equal(rows[0].meeting_url, undefined);
  assert.equal(rows[0]._convid, undefined);
  assert.equal(summary.aborted, "enrich_failed");
  const disabled = [row(CONV_READ)];
  await enrichMeetingLinks({ page: broken, rows: disabled, origin: ORIGIN, allowedOrigins: ALLOWED, scanConfig: { enabled: false } });
  assert.equal(disabled[0]._convid, undefined);
  passed.push("enrich_degrades");
}

console.log(JSON.stringify({ passed }));
