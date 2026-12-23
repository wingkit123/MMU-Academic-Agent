/**
 * Bounded Outlook Web meeting-link capture helpers. Nothing is sent, moved, deleted or clicked.
 *
 * Only approved online-class URLs (Teams, Google Meet, Zoom, eBwise class page) ever leave this
 * module; mail bodies and other hrefs are discarded. Candidate messages are opened by URL in ONE
 * temporary tab on the same Outlook origin; links inside them are never followed.
 *
 * Which rows may be opened:
 * - Confirmed-read academic rows (a "Mark as unread" control and no unread marker), as before.
 * - Confirmed-unread academic rows whose subject/preview carries a meeting hint (online, Teams,
 *   Zoom, class, lecture, tutorial, replacement, session, consultation ...) and that show no meeting
 *   URL yet. The user authorized this. Unread candidates go first, capped by maxUnread.
 * Unknown read state, unrelated unread mail and unread mail with a visible meeting URL stay unopened.
 *
 * Opening an unread message may mark it read in Outlook. The module never restores read state.
 * Rows retain the list state observed before scanning, and the summary counts attempted unread opens.
 */

export const MAX_URL_LEN = 2048;
export const DEFAULT_SCAN = Object.freeze({
  enabled: true,
  maxCandidates: 5,
  includeUnread: true,
  maxUnread: 3,
  budgetMs: 20000,
  navTimeoutMs: 8000,
  maxHrefs: 200,
});
const HARD_LIMITS = Object.freeze({ maxCandidates: 10, maxUnread: 5, budgetMs: 30000, navTimeoutMs: 10000, maxHrefs: 500 });

const BAD_URL_CHARS_RE = /[\s<>"'`\\\u0000-\u001f\u007f]/;
const HOST_RE = /^[a-z0-9-]+(?:\.[a-z0-9-]+)+$/;
const SAFELINKS_HOST_RE = /^[a-z0-9-]+\.safelinks\.protection\.outlook\.com$/;
const CONVID_RE = /^[A-Za-z0-9+/=_-]{8,512}$/;

const MARK_UNREAD_RE = /\bmark\s+as\s+unread\b|标记为未读|標記為未讀|设为未读|設為未讀/i;
const MARK_READ_RE = /\bmark\s+as\s+read\b|标记为已读|標記為已讀|设为已读|設為已讀/i;
const UNREAD_MARKER_RE = /\bunread\b|未读|未讀/i;

const ACADEMIC_SENDER_RE = /(?:@|\.)mmu\.edu\.my$/i;
const COURSE_CODE_RE = /\b[A-Z]{2,5}\d{3,5}[A-Z]?\b/;
const ACADEMIC_KW_RE = /\b(ebwise|clic|mmu|assignment|deadline|due|submit|submission|quiz|test|midterm|exam|final|timetable|attendance|replacement|reschedule|cancel(?:led)?|fyp|capstone|project|lecture|tutorial|lab|trimester|lecturer|class|consultation)\b/i;
const MEETING_HINT_RE = /\b(online|teams|meet|zoom|link|replacement|class|lecture|tutorial|lab|session|consultation|webex)\b|线上|網課|网课|补课|補課|会议|會議/i;
// Unread rows need an explicit online-meeting/class hint; generic words such as "link" are not enough.
const UNREAD_MEETING_HINT_RE = /\b(online|teams|zoom|webex|meet|meeting|webinar|class(?:es)?|lecture|tutorial|lab|replacement|session|consultation)\b|线上|線上|网课|網課|补课|補課|会议|會議|上课|上課|讲座|講座|辅导|輔導/i;

function clampInt(value, fallback, min, max) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(min, Math.min(max, Math.trunc(n)));
}

export function resolveScanConfig(raw) {
  const cfg = raw && typeof raw === "object" ? raw : {};
  const maxCandidates = clampInt(cfg.maxCandidates, DEFAULT_SCAN.maxCandidates, 0, HARD_LIMITS.maxCandidates);
  return {
    enabled: cfg.enabled !== false,
    maxCandidates,
    includeUnread: cfg.includeUnread !== false,
    maxUnread: Math.min(maxCandidates, clampInt(cfg.maxUnread, DEFAULT_SCAN.maxUnread, 0, HARD_LIMITS.maxUnread)),
    budgetMs: clampInt(cfg.budgetMs, DEFAULT_SCAN.budgetMs, 0, HARD_LIMITS.budgetMs),
    navTimeoutMs: clampInt(cfg.navTimeoutMs, DEFAULT_SCAN.navTimeoutMs, 1000, HARD_LIMITS.navTimeoutMs),
    maxHrefs: clampInt(cfg.maxHrefs, DEFAULT_SCAN.maxHrefs, 1, HARD_LIMITS.maxHrefs),
  };
}

/** Return the canonical approved meeting URL, or null for anything else. */
export function normalizeMeetingUrl(raw) {
  if (typeof raw !== "string") return null;
  const s = raw.trim();
  if (!s || s.length > MAX_URL_LEN || BAD_URL_CHARS_RE.test(s)) return null;
  let u;
  try {
    u = new URL(s);
  } catch (_) {
    return null;
  }
  if (u.protocol !== "https:" || u.username || u.password || (u.port && u.port !== "443")) return null;
  const host = u.hostname.toLowerCase();
  if (!HOST_RE.test(host)) return null;
  let out = null;
  if (host === "teams.microsoft.com" || host === "meet.google.com" || host === "zoom.us" || host.endsWith(".zoom.us")) {
    if (!u.pathname || u.pathname === "/") return null;
    out = `https://${host}${u.pathname}${u.search}`;
  } else if (host === "ebwise.mmu.edu.my" && u.pathname === "/mod/page/view.php") {
    const id = u.searchParams.get("id");
    if (id && /^\d{1,12}$/.test(id)) out = `https://${host}/mod/page/view.php?id=${id}`;
  }
  if (!out || out.length > MAX_URL_LEN || BAD_URL_CHARS_RE.test(out)) return null;
  return out;
}

/** Accept an approved URL directly, or unwrap one level of Microsoft Safe Links (string decode only). */
export function approvedMeetingUrlFromHref(raw) {
  const direct = normalizeMeetingUrl(raw);
  if (direct) return direct;
  if (typeof raw !== "string" || raw.length > MAX_URL_LEN * 2) return null;
  let u;
  try {
    u = new URL(raw.trim());
  } catch (_) {
    return null;
  }
  if (u.protocol !== "https:" || u.username || u.password || !SAFELINKS_HOST_RE.test(u.hostname.toLowerCase())) return null;
  const inner = u.searchParams.get("url");
  return inner ? normalizeMeetingUrl(inner) : null;
}

export function pickMeetingUrl(hrefs) {
  if (!Array.isArray(hrefs)) return null;
  for (const href of hrefs) {
    const url = approvedMeetingUrlFromHref(href);
    if (url) return url;
  }
  return null;
}

export function meetingUrlFromText(text) {
  if (typeof text !== "string") return null;
  for (const match of text.matchAll(/https:\/\/[^\s<>"']+/gi)) {
    const url = approvedMeetingUrlFromHref(match[0].replace(/[)\]}>.,;]+$/g, ""));
    if (url) return url;
  }
  return null;
}

export function isValidConvId(value) {
  return typeof value === "string" && CONVID_RE.test(value);
}

/** "read" only with a mark-as-unread control, no mark-as-read control, and no unread marker. */
export function classifyReadEvidence({ ariaLabel = "", actionLabels = [], unreadFlag = false } = {}) {
  const aria = typeof ariaLabel === "string" ? ariaLabel : "";
  if (unreadFlag || UNREAD_MARKER_RE.test(aria)) return "unread";
  const labels = Array.isArray(actionLabels) ? actionLabels.filter((s) => typeof s === "string") : [];
  if (labels.some((s) => MARK_READ_RE.test(s))) return "unread";
  if (labels.some((s) => MARK_UNREAD_RE.test(s))) return "read";
  return "unknown";
}

export function isRelevantAcademicRow(row) {
  if (!row || typeof row !== "object") return false;
  const text = `${row.subject || ""}\n${row.preview || ""}`;
  return (
    ACADEMIC_SENDER_RE.test(String(row.sender_email || "").trim()) ||
    COURSE_CODE_RE.test(text) ||
    ACADEMIC_KW_RE.test(text)
  );
}

/** Pick bounded, confirmed-read, academic candidates that still lack a meeting URL. */
export function selectReadCandidates(rows, { limit = DEFAULT_SCAN.maxCandidates, exclude = [] } = {}) {
  if (!Array.isArray(rows) || limit <= 0) return [];
  const skip = new Set(exclude);
  const hinted = [];
  const plain = [];
  const seen = new Set();
  for (const row of rows) {
    if (!row || typeof row !== "object") continue;
    const convId = row._convid;
    if (!isValidConvId(convId) || skip.has(convId) || seen.has(convId)) continue;
    if (row.meeting_url) continue;
    if (row._read_evidence !== "read" || row.is_read !== true) continue;
    if (!isRelevantAcademicRow(row)) continue;
    if (meetingUrlFromText(`${row.subject || ""}\n${row.preview || ""}`)) continue;
    seen.add(convId);
    (MEETING_HINT_RE.test(`${row.subject || ""}\n${row.preview || ""}`) ? hinted : plain).push(convId);
  }
  return [...hinted, ...plain].slice(0, limit);
}

/** Positive read evidence from the list row, consistent with the row's is_read flag. */
export function isConfirmedReadRow(row) {
  return !!row && typeof row === "object" && row._read_evidence === "read" && row.is_read === true;
}

/** Positive unread evidence from the list row, consistent with the row's is_read flag. */
export function isConfirmedUnreadRow(row) {
  return !!row && typeof row === "object" && row._read_evidence === "unread" && row.is_read === false;
}

/** Confirmed-unread academic row with a meeting hint and no meeting URL visible or captured yet. */
export function isUnreadMeetingCandidate(row) {
  if (!isConfirmedUnreadRow(row) || !isValidConvId(row._convid) || row.meeting_url) return false;
  const text = `${row.subject || ""}\n${row.preview || ""}`;
  if (!ACADEMIC_SENDER_RE.test(String(row.sender_email || "").trim()) &&
      !COURSE_CODE_RE.test(text) && !/\b(mmu|ebwise|clic)\b/i.test(text)) return false;
  if (meetingUrlFromText(text)) return false;
  return UNREAD_MEETING_HINT_RE.test(text);
}

/**
 * Bounded scan list: up to maxUnread confirmed-unread meeting candidates first, then the existing
 * confirmed-read candidates (selectReadCandidates, unchanged), never more than limit in total.
 * Returns { convIds, unread } where unread lists the unread conversation IDs that made the cut.
 */
export function selectMeetingCandidates(
  rows,
  { limit = DEFAULT_SCAN.maxCandidates, maxUnread = DEFAULT_SCAN.maxUnread, includeUnread = true, exclude = [] } = {},
) {
  const cap = Number.isFinite(Number(limit)) ? Math.max(0, Math.trunc(Number(limit))) : 0;
  if (!Array.isArray(rows) || cap <= 0) return { convIds: [], unread: [] };
  const unreadCap = includeUnread ? Math.min(cap, Math.max(0, Math.trunc(Number(maxUnread) || 0))) : 0;
  const skip = new Set(exclude);
  const unread = [];
  for (const row of rows) {
    if (unread.length >= unreadCap) break;
    if (!isUnreadMeetingCandidate(row) || skip.has(row._convid) || unread.includes(row._convid)) continue;
    unread.push(row._convid);
  }
  const read = selectReadCandidates(rows, { limit: cap - unread.length, exclude: [...skip, ...unread] });
  return { convIds: [...unread, ...read], unread };
}

export function isAllowedOrigin(origin, allowedOrigins) {
  if (typeof origin !== "string" || !Array.isArray(allowedOrigins) || !allowedOrigins.includes(origin)) return false;
  try {
    const u = new URL(origin);
    return u.protocol === "https:" && u.origin === origin && !u.username && !u.password;
  } catch (_) {
    return false;
  }
}

export function isSameOrigin(rawUrl, origin) {
  try {
    const u = new URL(rawUrl);
    return u.origin === origin && !u.username && !u.password;
  } catch (_) {
    return false;
  }
}

export function buildInboxItemUrl(origin, convId, allowedOrigins) {
  if (!isAllowedOrigin(origin, allowedOrigins) || !isValidConvId(convId)) return null;
  const target = `${origin}/mail/inbox/id/${encodeURIComponent(convId)}`;
  try {
    const u = new URL(target);
    if (u.origin !== origin || u.search || u.hash) return null;
  } catch (_) {
    return null;
  }
  return target;
}

/**
 * Runs inside the Outlook page via page.evaluate; must stay self-contained (no closures).
 * Returns selection identity, the count of top-level message bodies, and capped raw hrefs from the
 * single body only. No body text is returned.
 */
export function collectReadingPaneState(maxHrefs) {
  const cap = Math.max(1, Math.min(Number(maxHrefs) || 200, 500));
  const selected = Array.from(document.querySelectorAll('[role="option"][aria-selected="true"]'));
  const bodies = Array.from(document.querySelectorAll('[id^="UniqueMessageBody_"]'));
  const top = bodies.filter((b) => !bodies.some((o) => o !== b && o.contains(b)));
  const hrefs = [];
  if (selected.length === 1 && top.length === 1) {
    for (const a of top[0].querySelectorAll("a[href]")) {
      if (hrefs.length >= cap) break;
      for (const attr of ["href", "originalsrc"]) {
        const value = a.getAttribute(attr) || "";
        if (value && value.length <= 4096 && hrefs.length < cap) hrefs.push(value);
      }
    }
  }
  return {
    url: location.href,
    selectedCount: selected.length,
    selectedConvIds: selected.slice(0, 3).map((el) => el.getAttribute("data-convid") || ""),
    bodyCount: top.length,
    hrefs,
  };
}

/** Accept a capture only when exactly one selected row matches expectedConvId and one body exists. */
export function resolveCapture(state, expectedConvId) {
  if (!state || typeof state !== "object") return { ok: false, reason: "invalid_state" };
  if (!isValidConvId(expectedConvId)) return { ok: false, reason: "invalid_convid" };
  const ids = Array.isArray(state.selectedConvIds) ? state.selectedConvIds : [];
  if (state.selectedCount !== 1 || ids.length !== 1) return { ok: false, reason: "selection_ambiguous" };
  if (ids[0] !== expectedConvId) return { ok: false, reason: "convid_mismatch" };
  if (state.bodyCount !== 1) return { ok: false, reason: "body_ambiguous" };
  return { ok: true, meetingUrl: pickMeetingUrl(state.hrefs) };
}

function withTimeout(promise, ms, code = "timeout") {
  let timer;
  return Promise.race([
    Promise.resolve(promise),
    new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(code)), Math.max(1, ms));
    }),
  ]).finally(() => clearTimeout(timer));
}

/** Read the already-selected message from the existing page DOM without clicking anything. */
export async function captureSelectedFromPage(page, { maxHrefs = DEFAULT_SCAN.maxHrefs, timeoutMs = 3000 } = {}) {
  try {
    const state = await withTimeout(page.evaluate(collectReadingPaneState, maxHrefs), timeoutMs);
    const ids = Array.isArray(state?.selectedConvIds) ? state.selectedConvIds : [];
    const expected = ids.length === 1 ? ids[0] : "";
    const res = resolveCapture(state, expected);
    return res.ok ? { convId: expected, meetingUrl: res.meetingUrl } : null;
  } catch (_) {
    return null;
  }
}

/**
 * Visit each selected candidate (confirmed read, or a permitted unread meeting candidate) in ONE
 * temporary tab of the existing browser context, then close that tab in finally. Only same-origin
 * inbox item URLs are navigated; links inside messages are never followed or clicked. Any origin
 * change (e.g. login redirect) aborts the scan.
 */
export async function scanReadCandidates({
  context,
  origin,
  allowedOrigins,
  convIds,
  budgetMs = DEFAULT_SCAN.budgetMs,
  navTimeoutMs = DEFAULT_SCAN.navTimeoutMs,
  maxHrefs = DEFAULT_SCAN.maxHrefs,
  clock = Date.now,
}) {
  const found = new Map();
  const stats = { candidates: Array.isArray(convIds) ? convIds.length : 0, scanned: 0, found: 0, skipped: 0, aborted: null, visitedIds: [] };
  if (!stats.candidates || budgetMs <= 0 || !context || typeof context.newPage !== "function") return { found, stats };
  if (!isAllowedOrigin(origin, allowedOrigins)) {
    stats.aborted = "origin_not_allowed";
    return { found, stats };
  }
  const deadline = clock() + budgetMs;
  const remaining = () => deadline - clock();
  let tab = null;
  try {
    const pendingTab = Promise.resolve(context.newPage());
    try {
      tab = await withTimeout(pendingTab, Math.max(1, Math.min(navTimeoutMs, remaining())), "tab_open_timeout");
    } catch (err) {
      // A late tab must not linger in the user's browser.
      pendingTab.then((late) => late && typeof late.close === "function" && late.close()).catch(() => {});
      throw err;
    }
    for (const convId of convIds) {
      if (remaining() < 500) {
        stats.aborted = "time_budget";
        break;
      }
      const target = buildInboxItemUrl(origin, convId, allowedOrigins);
      if (!target) {
        stats.skipped += 1;
        continue;
      }
      stats.scanned += 1;
      // Recorded before navigating: an attempted open may already have changed the read state.
      stats.visitedIds.push(convId);
      try {
        const navMs = Math.max(1, Math.min(navTimeoutMs, remaining()));
        await withTimeout(tab.goto(target, { waitUntil: "domcontentloaded", timeout: navMs }), navMs + 250, "nav_timeout");
        if (!isSameOrigin(await tab.url(), origin)) {
          stats.aborted = "origin_changed";
          break;
        }
        if (typeof tab.waitForSelector === "function") {
          for (const sel of ['[id^="UniqueMessageBody_"]', '[role="option"][aria-selected="true"][data-convid]']) {
            const waitMs = Math.min(navTimeoutMs, remaining());
            if (waitMs <= 0) break;
            try {
              await withTimeout(tab.waitForSelector(sel, { timeout: waitMs }), waitMs + 250);
            } catch (_) {
              // Fall through; resolveCapture rejects incomplete panes.
            }
          }
        }
        const evalMs = Math.max(1, Math.min(3000, remaining()));
        const state = await withTimeout(tab.evaluate(collectReadingPaneState, maxHrefs), evalMs, "eval_timeout");
        if (!isSameOrigin(state?.url, origin)) {
          stats.aborted = "origin_changed";
          break;
        }
        const res = resolveCapture(state, convId);
        if (res.ok && res.meetingUrl) {
          found.set(convId, res.meetingUrl);
          stats.found += 1;
        } else {
          stats.skipped += 1;
        }
      } catch (_) {
        stats.skipped += 1;
      }
    }
  } catch (_) {
    stats.aborted = stats.aborted || "tab_unavailable";
  } finally {
    if (tab && typeof tab.close === "function") {
      try {
        await withTimeout(tab.close(), 3000, "close_timeout");
      } catch (_) {
        // Session verification after close will fail closed if the tab survived.
      }
    }
  }
  return { found, stats };
}

/**
 * Enrich extracted rows in place with approved meeting_url values; strips internal fields.
 * Always resolves; every failure degrades to preview-only rows. The summary holds counts only.
 * Rows keep the is_read value observed in the list; unread_opened says how many unread messages
 * were opened (Outlook may have marked them read).
 */
export async function enrichMeetingLinks({ page, rows, origin, allowedOrigins, scanConfig, clock = Date.now }) {
  const cfg = resolveScanConfig(scanConfig);
  const summary = { selected: 0, candidates: 0, unread_candidates: 0, scanned: 0, unread_opened: 0, found: 0, unread_found: 0, aborted: null };
  try {
    if (!cfg.enabled || !Array.isArray(rows) || !rows.length || !page) return summary;
    const byConv = new Map();
    for (const row of rows) {
      if (!row || !isValidConvId(row._convid)) continue;
      if (!row.meeting_url && isRelevantAcademicRow(row)) {
        const visibleUrl = meetingUrlFromText(`${row.subject || ""}\n${row.preview || ""}`);
        if (visibleUrl) row.meeting_url = visibleUrl;
      }
      if (!byConv.has(row._convid)) byConv.set(row._convid, row);
    }
    const exclude = [];
    const selected = await captureSelectedFromPage(page, { maxHrefs: cfg.maxHrefs });
    if (selected && byConv.has(selected.convId)) {
      exclude.push(selected.convId);
      if (selected.meetingUrl) {
        byConv.get(selected.convId).meeting_url = selected.meetingUrl;
        summary.selected = 1;
      }
    }
    const { convIds, unread } = selectMeetingCandidates(rows, {
      limit: cfg.maxCandidates,
      maxUnread: cfg.maxUnread,
      includeUnread: cfg.includeUnread,
      exclude,
    });
    const unreadSet = new Set(unread);
    summary.candidates = convIds.length;
    summary.unread_candidates = unread.length;
    if (convIds.length) {
      const context = typeof page.context === "function" ? page.context() : null;
      const { found, stats } = await scanReadCandidates({
        context,
        origin,
        allowedOrigins,
        convIds,
        budgetMs: cfg.budgetMs,
        navTimeoutMs: cfg.navTimeoutMs,
        maxHrefs: cfg.maxHrefs,
        clock,
      });
      summary.scanned = stats.scanned;
      summary.aborted = stats.aborted;
      summary.unread_opened = (stats.visitedIds || []).filter((id) => unreadSet.has(id)).length;
      for (const [convId, url] of found) {
        const row = byConv.get(convId);
        if (row && !row.meeting_url) {
          row.meeting_url = url;
          summary.found += 1;
          if (unreadSet.has(convId)) summary.unread_found += 1;
        }
      }
    }
  } catch (_) {
    summary.aborted = summary.aborted || "enrich_failed";
  } finally {
    stripInternalFields(rows);
  }
  return summary;
}

export function stripInternalFields(rows) {
  if (!Array.isArray(rows)) return rows;
  for (const row of rows) {
    if (!row || typeof row !== "object") continue;
    for (const key of Object.keys(row)) {
      if (key.startsWith("_")) delete row[key];
    }
    if (row.meeting_url != null && !normalizeMeetingUrl(row.meeting_url)) delete row.meeting_url;
  }
  return rows;
}
