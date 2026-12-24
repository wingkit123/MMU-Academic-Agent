// Service worker: opens the side panel from the toolbar icon and stores CLiC captures.
// It has no timers, alarms or network access of its own.
"use strict";

const CLIC_ORIGIN = "https://clic.mmu.edu.my";
const SESSION_KINDS = new Set(["expired", "signed_out", "active"]);
// Kinds accepted only from the top-level CLiC page (frameId 0).
const TOP_FRAME_KINDS = new Set([...SESSION_KINDS, "attendance_blocked"]);
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const CONTROL = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]/g;

function enablePanelOnClick() {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
}
chrome.runtime.onInstalled.addListener(enablePanelOnClick);
chrome.runtime.onStartup.addListener(enablePanelOnClick);
enablePanelOnClick();

function str(value, max) {
  return typeof value === "string" ? value.replace(CONTROL, " ").replace(/\s+/g, " ").trim().slice(0, max) : "";
}

function pct(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100 ? value : null;
}

function cleanSchedule(data) {
  const records = (Array.isArray(data && data.records) ? data.records : [])
    .slice(0, 120)
    .map((r) => ({
      day: WEEKDAYS.includes(r && r.day) ? r.day : null,
      date_label: str(r && r.date_label, 40) || null,
      start_time: str(r && r.start_time, 12),
      course_code: str(r && r.course_code, 20),
      course_component: str(r && r.course_component, 20),
      room: str(r && r.room, 80),
      status: str(r && r.status, 20),
    }))
    .filter((r) => r.course_code && /^\d{1,2}:\d{2}\s*[AP]M$/.test(r.start_time));
  return { term: str(data && data.term, 80) || null, records };
}

function cleanAttendance(data) {
  const records = (Array.isArray(data && data.records) ? data.records : [])
    .slice(0, 80)
    .map((r) => ({
      class_number: str(r && r.class_number, 20),
      course_code: str(r && r.course_code, 20),
      course_component: str(r && r.course_component, 30),
      course_description: str(r && r.course_description, 120),
      current_attendance_pct: pct(r && r.current_attendance_pct),
      barring_process_attendance_pct: pct(r && r.barring_process_attendance_pct),
      last_updated_date: str(r && r.last_updated_date, 40) || null,
      at_risk: Boolean(r && r.at_risk),
    }))
    .filter((r) => r.course_code || r.class_number);
  const threshold = pct(data && data.barring_threshold_pct);
  return { term: str(data && data.term, 80) || null, barring_threshold_pct: threshold === null ? 80 : threshold, records };
}

async function storeCapture(kind, data) {
  const now = Date.now();
  if (kind === "expired" || kind === "signed_out") {
    await chrome.storage.local.set({ clic_status: { state: kind === "expired" ? "session_expired" : "signed_out", at: now } });
    return;
  }
  if (kind === "active") {
    // A later normal CLiC page replaces an earlier timeout record; without this, signing in again
    // and browsing CLiC left "session expired" in place until a schedule or attendance capture.
    await chrome.storage.local.set({ clic_status: { state: "active", at: now } });
    return;
  }
  if (kind === "schedule") {
    const clean = cleanSchedule(data);
    if (!clean.records.length) return;
    await chrome.storage.local.set({ clic_schedule: { capturedAt: now, ...clean }, clic_status: { state: "ok", at: now } });
    return;
  }
  if (kind === "attendance") {
    const clean = cleanAttendance(data);
    if (!clean.records.length) return;
    // Real records replace an earlier Finance block notice.
    await chrome.storage.local.set({
      clic_attendance: { capturedAt: now, ...clean },
      clic_attendance_status: { state: "ok", at: now },
      clic_status: { state: "ok", at: now },
    });
    return;
  }
  if (kind === "attendance_blocked") {
    // CLiC showed the Finance Department notice instead of the table. Stored on its own key so the
    // last saved clic_attendance copy stays available and can be shown with its date.
    if (!data || data.reason !== "finance") return;
    await chrome.storage.local.set({ clic_attendance_status: { state: "finance_blocked", at: now } });
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (sender.id !== chrome.runtime.id || !msg || msg.type !== "clic_capture") return;
  let origin = "";
  try {
    origin = new URL(sender.url || "").origin;
  } catch (_) {
    return;
  }
  // Only the CLiC content script may write CLiC data.
  if (origin !== CLIC_ORIGIN || !sender.tab) return;
  // Session status comes from the top-level CLiC page only (frameId 0). A hidden or embedded frame
  // must not mark the whole session expired or signed in. Schedule and attendance captures are still
  // accepted from any CLiC frame, because PeopleSoft can show them inside a frame. The Finance attendance
  // block notice is top-frame only, like the session status.
  if (TOP_FRAME_KINDS.has(msg.kind) && sender.frameId !== 0) {
    sendResponse({ ok: false, ignored: "not_top_frame" });
    return;
  }
  storeCapture(msg.kind, msg.data).then(
    () => sendResponse({ ok: true }),
    () => sendResponse({ ok: false })
  );
  return true;
});
