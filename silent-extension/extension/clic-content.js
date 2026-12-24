// Passive CLiC reader. Runs only on https://clic.mmu.edu.my pages (every frame).
// It never clicks, types, navigates or submits. It reads the visible page text and tables,
// and sends parsed class schedule / attendance records to the extension's own service worker.
(function () {
  "use strict";
  if (globalThis.__mmuClicReader) return;
  globalThis.__mmuClicReader = true;

  const parser = globalThis.MMUClicParser;
  const sent = { schedule: "", attendance: "", attendance_blocked: "", status: "" };
  const isTop = window.top === window;
  let timer = null;
  let observer = null;
  let stopped = false;

  function extractTables() {
    return [...document.querySelectorAll("table")].slice(0, 60).map((table) => ({
      headers: [...table.querySelectorAll("th")]
        .map((th) => (th.textContent || "").trim())
        .filter(Boolean)
        .slice(0, 40),
      rows: [...table.querySelectorAll("tbody tr, tr")]
        .slice(0, 200)
        .map((tr) => [...tr.querySelectorAll("td")].map((td) => (td.textContent || "").trim().slice(0, 300)))
        .filter((cells) => cells.some(Boolean)),
    }));
  }

  function stop() {
    stopped = true;
    if (observer) observer.disconnect();
    clearTimeout(timer);
  }

  async function send(kind, data, force) {
    // Session reports share one slot so a page that goes expired -> signed in -> expired reports every change.
    const slot = kind === "expired" || kind === "signed_out" || kind === "active" ? "status" : kind;
    const signature = kind + ":" + JSON.stringify(data || null);
    if (!force && sent[slot] === signature) return true;
    let reply;
    try {
      // Resolves after the service worker has saved the value (it answers once chrome.storage is written).
      reply = await chrome.runtime.sendMessage({ type: "clic_capture", kind: kind, data: data || null });
    } catch (_) {
      // The extension was reloaded or removed: this old copy of the script must go quiet.
      if (!chrome.runtime || !chrome.runtime.id) stop();
      return false;
    }
    const ok = Boolean(reply && reply.ok);
    // Remember only what was stored. Before, the signature was saved before delivery, so a message that
    // never reached storage was never sent again and an old "session expired" stayed.
    if (ok) sent[slot] = signature;
    return ok;
  }

  // A PeopleSoft portal page (/psc/ or /psp/) with no password box, in the top frame. This only says the
  // page is not the sign-in or timeout page; schedule and attendance still need their own pages.
  function looksSignedIn() {
    return isTop && /^\/ps[cp]\//i.test(location.pathname) && !document.querySelector('input[type="password"]');
  }

  async function scan(force) {
    if (stopped || !document.body) return { ok: false };
    const bodyText = (document.body.innerText || "").slice(0, 40000);
    // A frame that is not drawn (zero size) returns its raw text from innerText, inline scripts
    // included, and PeopleSoft scripts can contain "cmd=expire" timeout URLs. Check only the URL there.
    const rendered = window.innerWidth > 0 && window.innerHeight > 0;
    const path = { url_path: location.pathname.slice(0, 200) };
    const page = parser.sessionPage(location.href, rendered ? bodyText : "");
    if (page) {
      // Only the top-level page reports the session (the service worker ignores other frames too).
      const stored = isTop ? await send(page, path, force) : false;
      return { ok: true, top: isTop, session: isTop ? page : null, stored };
    }
    let session = null;
    let stored = false;
    if (looksSignedIn()) {
      // Never forced: a Refresh or panel open must not re-confirm a static page that may have timed out.
      // Not yet stored (first load, or an earlier send failed) still sends, because only a stored report is remembered.
      session = "active";
      stored = await send("active", path, false);
    }
    const schedule = parser.parseClassSchedule(bodyText);
    if (schedule.records.length) await send("schedule", schedule, force);
    const attendance = parser.parseAttendanceFromTables(extractTables(), bodyText);
    if (attendance.records.length) {
      // Records replace a block notice in the service worker, so a later notice on this page must be sent again.
      if (await send("attendance", attendance, force)) sent.attendance_blocked = "";
    } else if (isTop && rendered && parser.isAttendanceFinanceBlocked(bodyText)) {
      // Top frame only, and only the drawn page text: the visible Finance notice in place of the table.
      if (await send("attendance_blocked", { reason: "finance" }, force)) sent.attendance = "";
    }
    return { ok: true, top: isTop, session, stored };
  }

  function queueScan() {
    clearTimeout(timer);
    timer = setTimeout(() => scan(false).catch(() => {}), 1500);
  }

  // "clic_rescan" goes to the top frame only; "clic_rescan_frames" lets embedded frames re-read their tables.
  chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (sender.id !== chrome.runtime.id || !msg) return;
    if (msg.type !== "clic_rescan" && !(msg.type === "clic_rescan_frames" && !isTop)) return;
    scan(true).then(sendResponse, () => sendResponse({ ok: false }));
    return true;
  });

  scan(false).catch(() => {});
  // PeopleSoft re-renders parts of the page without a full load; re-read after it settles.
  observer = new MutationObserver(queueScan);
  observer.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
})();
