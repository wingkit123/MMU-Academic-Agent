// Side panel UI. Reads chrome.storage.local, refreshes eBwise on request and asks open CLiC tabs to re-read.
// All portal values are rendered with textContent; links are limited to the two MMU portal origins.
"use strict";

const TZ = "Asia/Kuala_Lumpur";
const EBWISE = "https://ebwise.mmu.edu.my";
const CLIC = "https://clic.mmu.edu.my";
const CLIC_PAGE =
  CLIC + "/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_AGSTARTPAGE_NUI.GBL?CONTEXTIDPARAMS=TEMPLATE_ID%3aPTPPNAVCOL";
const CLIC_URLS = {
  schedule: CLIC_PAGE + "&scname=ADMN_CLASS_SCHEDULE&PTPPB_GROUPLET_ID=N_SSS_CLS_SCHDLE&CRefName=ADMN_NAVCOLL_10",
  attendance: CLIC_PAGE + "&scname=ADMN_ATTENDANCE&PTPPB_GROUPLET_ID=N_SSS_ATTDNCE&CRefName=ADMN_NAVCOLL_7",
  home: CLIC + "/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_LANDINGPAGE.GBL",
};
const DATA_KEYS = ["ebwise", "clic_schedule", "clic_attendance", "clic_status", "clic_attendance_status"];
const AUTO_REFRESH_MS = 15 * 60 * 1000;
const STALE_MS = { ebwise: 6 * 3600e3, schedule: 7 * 86400e3, attendance: 3 * 86400e3 };
const EBWISE_ERRORS = MMUEbwise.ERROR_CODES;
const EBWISE_SIGN_IN = ["login_required", "session_expired"];
// eBwise's own "Microsoft 365" login link. Opening it in this profile reuses the existing Microsoft 365
// session; the extension only opens the tab and never sees or stores credentials or tokens.
const EBWISE_SSO = EBWISE + "/auth/oidc/?source=loginpage";

const state = { data: {}, lang: "en", loaded: false, refreshing: false, clicTabs: 0, notice: "", clearArmed: false };

// ---------- helpers ----------
function t(key, vars) {
  const dict = MMU_I18N[state.lang] || MMU_I18N.en;
  let s = dict[key] != null ? dict[key] : MMU_I18N.en[key] != null ? MMU_I18N.en[key] : key;
  for (const [k, v] of Object.entries(vars || {})) s = s.split("{" + k + "}").join(String(v));
  return s;
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

function safeHref(url) {
  try {
    const u = new URL(url);
    if (u.protocol === "https:" && (u.origin === EBWISE || u.origin === CLIC) && !u.username && !u.password) return u.href;
  } catch (_) {
    // fall through
  }
  return null;
}

function link(text, url) {
  const href = safeHref(url);
  if (!href) return el("span", null, text);
  const a = el("a", null, text);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function button(text, onClick, cls) {
  const b = el("button", cls || null, text);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

function openTab(url) {
  const href = safeHref(url);
  if (href) chrome.tabs.create({ url: href });
}

function locale() {
  return state.lang === "zh" ? "zh-CN" : "en-MY";
}

function fmt(ms, opts) {
  return new Intl.DateTimeFormat(locale(), { timeZone: TZ, ...opts }).format(new Date(ms));
}

function dayKey(ms) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(ms));
}

function ago(ms) {
  const minutes = Math.max(0, Math.round((Date.now() - ms) / 60000));
  if (minutes < 1) return t("just_now");
  if (minutes < 60) return t("min_ago", { n: minutes });
  const hours = Math.round(minutes / 60);
  if (hours < 48) return t("hours_ago", { n: hours });
  return t("days_ago", { n: Math.round(hours / 24) });
}

function clockMinutes(value) {
  const m = /^(\d{1,2}):(\d{2})\s*([AP]M)?$/i.exec(value || "");
  if (!m) return 24 * 60;
  let h = Number(m[1]) % 12;
  if (m[3] && m[3].toUpperCase() === "PM") h += 12;
  if (!m[3]) h = Number(m[1]);
  return h * 60 + Number(m[2]);
}

function card(id, titleKey) {
  const section = document.getElementById(id);
  section.replaceChildren();
  const h = el("h2", null, t(titleKey));
  h.id = id + "-h";
  section.setAttribute("aria-labelledby", h.id);
  section.append(h);
  return section;
}

// ---------- source status ----------
function ebwiseStatus() {
  const e = state.data.ebwise;
  if (state.refreshing) return { cls: "busy", text: t("refreshing"), detail: e && e.fetchedAt ? t("updated", { time: ago(e.fetchedAt) }) : "" };
  if (!e) return { cls: "missing", text: t("missing"), detail: "" };
  if (e.lastError && (!e.fetchedAt || e.lastAttemptAt > e.fetchedAt)) {
    const code = EBWISE_ERRORS.includes(e.lastError) ? e.lastError : "unavailable";
    return { cls: "error", code, text: t("err_" + code), detail: e.fetchedAt ? t("showing_saved", { time: ago(e.fetchedAt) }) : "" };
  }
  if (!e.fetchedAt) return { cls: "missing", text: t("missing"), detail: "" };
  const cls = Date.now() - e.fetchedAt > STALE_MS.ebwise ? "stale" : "fresh";
  return { cls, text: t(cls), detail: t("updated", { time: ago(e.fetchedAt) }) };
}

// The latest attendance report from CLiC was the Finance Department block notice (newer than any saved records).
function attendanceFinanceBlock() {
  const s = state.data.clic_attendance_status;
  const att = state.data.clic_attendance;
  if (!s || s.state !== "finance_blocked" || !Number.isFinite(s.at)) return null;
  return s.at > ((att && att.capturedAt) || 0) ? s : null;
}

function savedAt(ms) {
  return fmt(ms, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
}

function clicStatus(kind) {
  const saved = state.data[kind === "schedule" ? "clic_schedule" : "clic_attendance"];
  const status = state.data.clic_status;
  const captured = saved && saved.capturedAt;
  const block = kind === "attendance" ? attendanceFinanceBlock() : null;
  const sessionError = status && (status.state === "session_expired" || status.state === "signed_out") && status.at > (captured || 0);
  if (block && !(sessionError && status.at > block.at)) {
    return {
      cls: "error",
      text: t("err_attendance_finance"),
      detail: captured ? t("attendance_last_saved", { date: savedAt(captured), time: ago(captured) }) : "",
    };
  }
  if (sessionError) {
    const key = status.state === "signed_out" ? "err_clic_signed_out" : "err_clic_expired";
    return { cls: "error", text: t(key), detail: captured ? t("showing_saved", { time: ago(captured) }) : "" };
  }
  if (!captured) return { cls: "missing", text: t("missing_clic"), detail: "" };
  const cls = Date.now() - captured > STALE_MS[kind] ? "stale" : "fresh";
  return { cls, text: t(cls), detail: t("updated", { time: ago(captured) }) };
}

// ---------- rendering ----------
function renderStatic() {
  document.documentElement.lang = t("html_lang");
  document.title = t("title");
  document.getElementById("title").textContent = t("title");
  document.getElementById("tagline").textContent = t("tagline");
  const lang = document.getElementById("lang");
  lang.textContent = t("lang_toggle");
  lang.setAttribute("aria-label", t("lang_label"));
  const refresh = document.getElementById("refresh");
  refresh.textContent = state.refreshing ? t("refreshing") : t("refresh");
  refresh.disabled = state.refreshing;
  document.getElementById("openEbwise").textContent = t("open_ebwise");
  document.getElementById("openClic").textContent = t("open_clic");
}

function renderBanner() {
  const box = document.getElementById("banner");
  box.replaceChildren();
  const eb = ebwiseStatus();
  if (EBWISE_SIGN_IN.includes(eb.code)) {
    const b = el("div", "banner bad");
    b.append(el("p", null, t(eb.code === "session_expired" ? "banner_ebwise_expired" : "banner_login")), button(t("sign_in_ebwise"), () => openTab(EBWISE_SSO)));
    box.append(b);
  } else if (eb.code === "permission_missing" || eb.code === "no_sesskey") {
    box.append(el("div", "banner bad", t("banner_" + eb.code)));
  }
  const st = state.data.clic_status;
  if (st && (st.state === "session_expired" || st.state === "signed_out") && clicStatus("schedule").cls === "error") {
    const b = el("div", "banner bad");
    b.append(el("p", null, t(st.state === "signed_out" ? "banner_clic_signed_out" : "banner_clic_expired")), button(t("sign_in_clic"), () => openTab(CLIC_URLS.home)));
    box.append(b);
  }
  if (state.notice) box.append(el("div", "banner info", state.notice));
}

function renderSources() {
  const section = card("sources", "sources");
  const rows = [
    ["src_ebwise", ebwiseStatus()],
    ["src_schedule", clicStatus("schedule")],
    ["src_attendance", clicStatus("attendance")],
  ];
  for (const [label, s] of rows) {
    const row = el("div", "source");
    row.append(el("span", null, t(label)), el("span", "pill " + s.cls, s.text));
    if (s.detail) row.append(el("span", "detail muted", s.detail));
    section.append(row);
  }
  section.append(el("p", "muted", state.clicTabs > 0 ? t("clic_live") : t("clic_note")));
}

function renderToday() {
  const section = card("today", "today_title");
  const now = Date.now();
  section.append(el("p", "muted", fmt(now, { weekday: "long", day: "numeric", month: "long", year: "numeric" })));
  const schedule = state.data.clic_schedule;
  if (!schedule || !Array.isArray(schedule.records) || !schedule.records.length) {
    section.append(el("p", "empty", state.loaded ? t("no_timetable") : t("loading")));
    section.append(button(t("open_schedule"), () => openTab(CLIC_URLS.schedule)));
    return;
  }
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", { timeZone: TZ, weekday: "long", month: "long", day: "numeric" })
      .formatToParts(new Date(now))
      .map((p) => [p.type, p.value])
  );
  const label = `${parts.weekday}, ${parts.month} ${Number(parts.day)}`;
  // A dated record must match today's date; an undated list-view record with a weekday matches today's weekday.
  const todays = schedule.records
    .filter((r) => (r.date_label ? r.date_label === label : r.day === parts.weekday) && r.status !== "Dropped")
    .sort((a, b) => clockMinutes(a.start_time) - clockMinutes(b.start_time));
  if (!todays.length) {
    section.append(el("p", "empty", t("no_classes", { time: ago(schedule.capturedAt) })));
  } else {
    const list = el("ul");
    for (const r of todays) {
      const li = el("li", "item");
      const what = el("div", "what");
      what.append(el("div", null, `${r.course_code} · ${r.course_component}`));
      what.append(el("div", "meta", r.room + (r.status && r.status !== "Enrolled" ? ` · ${r.status}` : "")));
      li.append(el("span", "when", r.start_time), what);
      list.append(li);
    }
    section.append(list);
  }
  if (schedule.records.some((r) => !r.date_label)) section.append(el("p", "muted", t("unknown_days")));
  if (schedule.term) section.append(el("p", "muted", t("term", { term: schedule.term })));
}

function dayHeading(ms) {
  const key = dayKey(ms);
  if (key === dayKey(Date.now())) return t("today_label");
  if (key === dayKey(Date.now() + 86400e3)) return t("tomorrow_label");
  return fmt(ms, { weekday: "short", day: "numeric", month: "short" });
}

function renderDeadlines() {
  const section = card("deadlines", "deadlines_title");
  const e = state.data.ebwise;
  if (!e || !e.fetchedAt) {
    section.append(el("p", "empty", state.refreshing || !state.loaded ? t("loading") : t("no_deadline_data")));
    return;
  }
  const events = (Array.isArray(e.events) ? e.events : []).filter((x) => Number.isFinite(x.time));
  if (!events.length) {
    section.append(el("p", "empty", t("no_deadlines")));
    return;
  }
  const shown = events.slice(0, 20);
  let currentDay = "";
  let list = null;
  for (const ev of shown) {
    const key = dayKey(ev.time);
    if (key !== currentDay) {
      currentDay = key;
      section.append(el("h3", null, dayHeading(ev.time)));
      list = el("ul");
      section.append(list);
    }
    const li = el("li", "item");
    const what = el("div", "what");
    const title = el("div");
    title.append(link(ev.name || "—", ev.url));
    if (ev.overdue || ev.time < Date.now()) title.append(el("span", "badge bad", t("overdue")));
    what.append(title);
    const meta = [ev.course, ev.action].filter(Boolean).join(" · ");
    if (meta) what.append(el("div", "meta", meta));
    li.append(el("span", "when", fmt(ev.time, { hour: "2-digit", minute: "2-digit", hour12: false })), what);
    list.append(li);
  }
  if (events.length > shown.length) section.append(el("p", "muted", t("more_items", { n: events.length - shown.length })));
}

function renderAnnouncements() {
  const section = card("announcements", "announcements_title");
  const e = state.data.ebwise;
  if (!e || !e.fetchedAt) {
    section.append(el("p", "empty", state.refreshing || !state.loaded ? t("loading") : t("no_deadline_data")));
    return;
  }
  if (e.announcementsState !== "ok") {
    section.append(el("p", "empty", t("announcements_unavailable")));
    return;
  }
  const items = Array.isArray(e.announcements) ? e.announcements : [];
  if (!items.length) {
    section.append(el("p", "empty", t("no_announcements")));
    return;
  }
  const list = el("ul");
  for (const a of items.slice(0, 10)) {
    const li = el("li", "item");
    const what = el("div", "what");
    const title = el("div");
    title.append(link(a.subject || "—", a.url));
    what.append(title);
    const meta = [a.course, a.author].filter(Boolean).join(" · ");
    if (meta) what.append(el("div", "meta", meta));
    li.append(el("span", "when", fmt(a.time, { day: "numeric", month: "short" })), what);
    list.append(li);
  }
  section.append(list);
}

function renderAttendance() {
  const section = card("attendance", "attendance_title");
  const att = state.data.clic_attendance;
  const hasRecords = Boolean(att && Array.isArray(att.records) && att.records.length);
  const block = attendanceFinanceBlock();
  if (block) {
    // Reopening the page does not lift this block, so no "Open CLiC attendance" button here.
    section.append(el("p", "empty", t("attendance_finance_blocked")));
    if (!hasRecords) return;
    if (Number.isFinite(att.capturedAt)) section.append(el("p", "muted", t("attendance_old_copy", { date: savedAt(att.capturedAt) })));
  }
  if (!hasRecords) {
    section.append(el("p", "empty", state.loaded ? t("no_attendance") : t("loading")));
    section.append(button(t("open_attendance"), () => openTab(CLIC_URLS.attendance)));
    return;
  }
  const threshold = typeof att.barring_threshold_pct === "number" ? att.barring_threshold_pct : 80;
  const records = [...att.records].sort((a, b) => {
    if (a.at_risk !== b.at_risk) return a.at_risk ? -1 : 1;
    return (a.current_attendance_pct == null ? 101 : a.current_attendance_pct) - (b.current_attendance_pct == null ? 101 : b.current_attendance_pct);
  });
  const list = el("ul");
  for (const r of records) {
    const li = el("li", r.at_risk ? "att risk" : "att");
    const name = el("span", null, [r.course_code, r.course_component].filter(Boolean).join(" · ") || r.class_number);
    if (r.at_risk) name.append(el("span", "badge bad", t("at_risk", { pct: threshold })));
    const pct = r.current_attendance_pct == null ? t("not_recorded") : `${r.current_attendance_pct}%`;
    li.append(name, el("span", "pct", pct));
    list.append(li);
  }
  section.append(list);
  if (att.term) section.append(el("p", "muted", t("term", { term: att.term })));
}

const FEEDBACK_LINKS = Object.freeze({
  form: "https://forms.gle/JXTtbiwBb6zJVbfc9",
  github: "https://github.com/wingkit123/MMU-Academic-Agent/issues/new/choose",
});

function renderFooter() {
  const footer = document.getElementById("footer");
  footer.replaceChildren(el("p", null, t("footer_privacy")));
  const linkNodes = [];
  for (const [key, url] of [
    ["feedback_form", FEEDBACK_LINKS.form],
    ["feedback_github", FEEDBACK_LINKS.github],
  ]) {
    if (typeof url === "string" && url.startsWith("https://")) {
      if (linkNodes.length) linkNodes.push(document.createTextNode(" · "));
      const a = el("a", null, t(key));
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      linkNodes.push(a);
    }
  }
  if (linkNodes.length) {
    const p = el("p", "muted");
    p.append(...linkNodes);
    footer.append(p);
  }
  footer.append(
    button(state.clearArmed ? t("clear_confirm") : t("clear"), async () => {
      if (!state.clearArmed) {
        state.clearArmed = true;
        renderFooter();
        setTimeout(() => {
          state.clearArmed = false;
          renderFooter();
        }, 5000);
        return;
      }
      state.clearArmed = false;
      await chrome.storage.local.remove(DATA_KEYS);
      state.notice = t("cleared");
      render();
    }, "ghost")
  );
}

function render() {
  renderStatic();
  renderBanner();
  renderSources();
  renderToday();
  renderDeadlines();
  renderAnnouncements();
  renderAttendance();
  renderFooter();
}

// ---------- refresh ----------
async function countClicTabs() {
  try {
    const tabs = await chrome.tabs.query({ url: CLIC + "/*" });
    state.clicTabs = tabs.length;
    return tabs;
  } catch (_) {
    state.clicTabs = 0;
    return [];
  }
}

async function rescanClic() {
  const tabs = await countClicTabs();
  let unreachable = 0;
  for (const tab of tabs) {
    let reply = null;
    try {
      // Top frame first, awaited: it answers only after the service worker has saved the session status.
      reply = await chrome.tabs.sendMessage(tab.id, { type: "clic_rescan" }, { frameId: 0 });
    } catch (_) {
      reply = null;
    }
    if (!reply || !reply.ok) {
      // No working content script in that tab (opened before the extension was installed or reloaded).
      unreachable++;
      continue;
    }
    try {
      await chrome.tabs.sendMessage(tab.id, { type: "clic_rescan_frames" });
    } catch (_) {
      // The tab has no embedded CLiC frames.
    }
  }
  if (unreachable) state.notice = t("clic_reload_tab");
}

// Panel open without an eBwise refresh: still ask the open CLiC tabs, so an old CLiC status is replaced.
async function checkClic() {
  if (state.refreshing) return;
  await rescanClic();
  state.data = await chrome.storage.local.get(DATA_KEYS);
  if (!state.refreshing) render();
}

async function refreshEbwise() {
  const stored = await chrome.storage.local.get("ebwise");
  const previous = stored.ebwise || {};
  const attemptAt = Date.now();
  try {
    const result = await MMUEbwise.refresh();
    await chrome.storage.local.set({ ebwise: { ...result, fetchedAt: Date.now(), lastAttemptAt: attemptAt, lastError: null } });
  } catch (err) {
    await chrome.storage.local.set({ ebwise: { ...previous, lastAttemptAt: attemptAt, lastError: MMUEbwise.errorCode(err) } });
  }
}

async function refreshAll() {
  if (state.refreshing) return;
  state.refreshing = true;
  state.notice = "";
  render();
  await Promise.allSettled([refreshEbwise(), rescanClic()]);
  state.data = await chrome.storage.local.get(DATA_KEYS);
  state.refreshing = false;
  render();
}

// ---------- wiring ----------
document.getElementById("refresh").addEventListener("click", refreshAll);
document.getElementById("openEbwise").addEventListener("click", () => openTab(EBWISE + "/my/"));
document.getElementById("openClic").addEventListener("click", () => openTab(CLIC_URLS.schedule));
document.getElementById("lang").addEventListener("click", async () => {
  state.lang = state.lang === "zh" ? "en" : "zh";
  await chrome.storage.local.set({ lang: state.lang });
  render();
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return;
  let changed = false;
  for (const key of DATA_KEYS) {
    if (key in changes) {
      if (changes[key].newValue === undefined) delete state.data[key];
      else state.data[key] = changes[key].newValue;
      changed = true;
    }
  }
  if (changed && !state.refreshing) render();
});

let tabTimer = null;
function onTabsChanged() {
  clearTimeout(tabTimer);
  tabTimer = setTimeout(async () => {
    const before = state.clicTabs;
    await countClicTabs();
    if (before !== state.clicTabs) renderSources();
  }, 500);
}
chrome.tabs.onUpdated.addListener((_id, info) => {
  if (info.url || info.status === "complete") onTabsChanged();
});
chrome.tabs.onRemoved.addListener(onTabsChanged);

(async function init() {
  const stored = await chrome.storage.local.get(["lang", ...DATA_KEYS]);
  state.lang = stored.lang === "zh" || stored.lang === "en" ? stored.lang : /^zh/i.test(navigator.language || "") ? "zh" : "en";
  delete stored.lang;
  state.data = stored;
  await countClicTabs();
  state.loaded = true;
  render();
  // Keep "updated … ago" labels current while the panel stays open.
  setInterval(() => {
    if (!state.refreshing) render();
  }, 60000);
  const e = state.data.ebwise;
  // A saved error is re-checked on every open: signing in after a failed attempt must not keep
  // showing "signed out" for up to 15 minutes.
  if (!e || !e.fetchedAt || e.lastError || Date.now() - (e.lastAttemptAt || e.fetchedAt) > AUTO_REFRESH_MS) refreshAll();
  else checkClic();
})();
