// Read-only eBwise (Moodle) reader for the side panel.
// Reuses the Chrome session cookie the student already has for ebwise.mmu.edu.my.
// Only the functions in READ_ONLY can be called; none of them change anything in eBwise.
(function (root) {
  "use strict";

  const ORIGIN = "https://ebwise.mmu.edu.my";
  const READ_ONLY = new Set([
    "core_calendar_get_action_events_by_timesort",
    "core_course_get_enrolled_courses_by_timeline_classification",
    "mod_forum_get_forums_by_courses",
    "mod_forum_get_forum_discussions",
  ]);
  const LOGIN_CODES = new Set(["servicerequireslogin", "requireloginerror", "notloggedin", "sitepolicynotagreed"]);
  // Moodle answers with these when the cookie still exists but the session behind it has ended.
  const EXPIRED_CODES = new Set(["invalidsesskey", "sessionexpired"]);
  const ERROR_CODES = ["login_required", "session_expired", "permission_missing", "no_sesskey", "network", "unavailable", "moodle_error"];
  const DAY = 86400;
  const CONTROL = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]/g;

  class EbwiseError extends Error {
    constructor(code) {
      super(code);
      this.code = code;
    }
  }

  function text(value, max) {
    return typeof value === "string" ? value.replace(CONTROL, " ").replace(/\s+/g, " ").trim().slice(0, max) : "";
  }

  function ebwiseUrl(value) {
    try {
      const url = new URL(value, ORIGIN);
      return url.origin === ORIGIN && !url.username && !url.password ? url.href : null;
    } catch (_) {
      return null;
    }
  }

  async function hasSiteAccess() {
    try {
      return await chrome.permissions.contains({ origins: [ORIGIN + "/*"] });
    } catch (_) {
      return true; // Permissions API unavailable: let the request itself decide.
    }
  }

  function isLoginUrl(value) {
    try {
      const url = new URL(value);
      return url.origin === ORIGIN && url.pathname.startsWith("/login/");
    } catch (_) {
      return false;
    }
  }

  async function getSesskey() {
    // Without site access Chrome attaches no eBwise cookie, and Moodle's redirect to its sign-in
    // page would look exactly like a signed-out session.
    if (!(await hasSiteAccess())) throw new EbwiseError("permission_missing");
    let response;
    try {
      // Follow same-site redirects (for example /my/ -> /my/courses.php when the Dashboard is
      // turned off) so a signed-in student is not reported as signed out.
      response = await fetch(ORIGIN + "/my/", { credentials: "include", redirect: "follow", cache: "no-store" });
    } catch (_) {
      // Either the network failed, or eBwise redirected to another site (single sign-on) that the
      // extension may not read. A request that does not follow redirects tells the two apart.
      let probe;
      try {
        probe = await fetch(ORIGIN + "/my/", { credentials: "include", redirect: "manual", cache: "no-store" });
      } catch (_) {
        throw new EbwiseError("network");
      }
      throw new EbwiseError(probe.type === "opaqueredirect" ? "login_required" : "network");
    }
    if (isLoginUrl(response.url)) throw new EbwiseError("login_required");
    if (!response.ok) throw new EbwiseError("unavailable");
    const html = await response.text();
    if (/<form[^>]+id=["']login["']/i.test(html)) throw new EbwiseError("login_required");
    const match = html.match(/"sesskey"\s*:\s*"([A-Za-z0-9]{6,40})"/);
    // Neither the sign-in form nor a normal signed-in page: report that, do not guess "signed out".
    if (!match) throw new EbwiseError("no_sesskey");
    return match[1];
  }

  async function call(sesskey, methodname, args) {
    if (!READ_ONLY.has(methodname)) throw new EbwiseError("not_allowed");
    const url =
      ORIGIN + "/lib/ajax/service.php?sesskey=" + encodeURIComponent(sesskey) + "&info=" + encodeURIComponent(methodname);
    let response;
    try {
      response = await fetch(url, {
        method: "POST",
        credentials: "include",
        redirect: "manual",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify([{ index: 0, methodname: methodname, args: args }]),
      });
    } catch (_) {
      throw new EbwiseError("network");
    }
    if (response.type === "opaqueredirect") throw new EbwiseError("login_required");
    if (!response.ok) throw new EbwiseError(response.status === 401 || response.status === 403 ? "login_required" : "unavailable");
    let json;
    try {
      json = await response.json();
    } catch (_) {
      throw new EbwiseError("unavailable");
    }
    const first = Array.isArray(json) ? json[0] : json;
    if (!first || typeof first !== "object") throw new EbwiseError("unavailable");
    if (first.error) {
      const code = String((first.exception && first.exception.errorcode) || first.errorcode || "");
      throw new EbwiseError(LOGIN_CODES.has(code) ? "login_required" : EXPIRED_CODES.has(code) ? "session_expired" : "moodle_error");
    }
    if (!Array.isArray(json)) throw new EbwiseError("unavailable");
    return first.data;
  }

  function mapEvent(e) {
    const course = (e && e.course) || {};
    const time = Number(e && e.timesort);
    if (!Number.isFinite(time)) return null;
    return {
      id: Number(e.id) || 0,
      name: text(e.activityname || e.name, 200),
      module: text(e.modulename, 30),
      time: time * 1000,
      course: text(course.shortname || course.fullname, 80),
      courseFull: text(course.fullname, 160),
      action: text(e.action && e.action.name, 60),
      overdue: Boolean(e.overdue),
      url: ebwiseUrl((e.action && e.action.url) || e.url),
    };
  }

  async function readDeadlines(sesskey, nowSec) {
    const data = await call(sesskey, "core_calendar_get_action_events_by_timesort", {
      timesortfrom: nowSec - 3 * DAY,
      timesortto: nowSec + 30 * DAY,
      limitnum: 50,
    });
    return (Array.isArray(data && data.events) ? data.events : [])
      .map(mapEvent)
      .filter(Boolean)
      .sort((a, b) => a.time - b.time);
  }

  async function readAnnouncements(sesskey, nowSec) {
    const enrolled = await call(sesskey, "core_course_get_enrolled_courses_by_timeline_classification", {
      classification: "inprogress",
      limit: 0,
      offset: 0,
      sort: "fullname",
    });
    const courses = new Map();
    for (const c of (enrolled && enrolled.courses) || []) {
      if (Number.isInteger(c.id)) courses.set(c.id, text(c.shortname || c.fullname, 80));
    }
    if (!courses.size) return [];
    const forums = await call(sesskey, "mod_forum_get_forums_by_courses", { courseids: [...courses.keys()].slice(0, 40) });
    const news = (Array.isArray(forums) ? forums : []).filter((f) => f && f.type === "news" && Number.isInteger(f.id)).slice(0, 20);
    const since = nowSec - 14 * DAY;
    const items = [];
    for (let i = 0; i < news.length; i += 4) {
      const batch = news.slice(i, i + 4);
      const results = await Promise.allSettled(
        batch.map((f) => call(sesskey, "mod_forum_get_forum_discussions", { forumid: f.id, page: 0, perpage: 5 }))
      );
      results.forEach((result, j) => {
        if (result.status !== "fulfilled") {
          if (result.reason && isAuthError(result.reason)) throw result.reason;
          return;
        }
        for (const d of (result.value && result.value.discussions) || []) {
          const created = Number(d.created || d.timemodified);
          if (!Number.isFinite(created) || created < since) continue;
          items.push({
            id: Number(d.discussion || d.id) || 0,
            subject: text(d.subject || d.name, 200),
            author: text(d.userfullname, 80),
            time: created * 1000,
            course: courses.get(batch[j].course) || "",
            url: ebwiseUrl("/mod/forum/discuss.php?d=" + encodeURIComponent(d.discussion || d.id)),
          });
        }
      });
    }
    return items.sort((a, b) => b.time - a.time).slice(0, 12);
  }

  async function refresh() {
    const nowSec = Math.floor(Date.now() / 1000);
    const sesskey = await getSesskey();
    const events = await readDeadlines(sesskey, nowSec);
    let announcements = [];
    let announcementsState = "ok";
    try {
      announcements = await readAnnouncements(sesskey, nowSec);
    } catch (err) {
      if (isAuthError(err)) throw err;
      announcementsState = "unavailable";
    }
    return { events, announcements, announcementsState };
  }

  function isAuthError(err) {
    return Boolean(err) && (err.code === "login_required" || err.code === "session_expired");
  }

  function errorCode(err) {
    const code = err && err.code;
    return ERROR_CODES.includes(code) ? code : "unavailable";
  }

  root.MMUEbwise = Object.freeze({ ORIGIN, ERROR_CODES, refresh, errorCode });
})(globalThis);
