/* global MMU_LOCAL_TOKEN */
importScripts("token.js");

const RECEIVER_URL = "http://127.0.0.1:18765";
const EBWISE_BASE = "https://ebwise.mmu.edu.my";
const ALARM_NAME = "mmu_ebwise_periodic_sync";
const NOTIFY_COOLDOWN_MS = 30 * 60 * 1000; // 30 minutes per failure key

async function notifyFailure(key, title, message, force = false) {
  const storeKey = `last_notify_${key}`;
  if (!force) {
    const data = await chrome.storage.local.get(storeKey);
    const lastMs = Number(data[storeKey] || 0);
    if (Date.now() - lastMs < NOTIFY_COOLDOWN_MS) return;
  }
  await chrome.storage.local.set({ [storeKey]: Date.now() });
  try {
    chrome.notifications.create(`mmu_err_${key}_${Date.now()}`, {
      type: "basic",
      iconUrl: chrome.runtime.getURL("icon128.png"),
      title,
      message,
      priority: 2,
    });
  } catch {
    // Ignore notification API errors
  }
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: 60 });
});

chrome.runtime.onStartup.addListener(() => {
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: 60 });
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM_NAME) {
    syncEbwiseSilent().catch(() => {});
  }
});

function cleanHtml(raw, maxLen = 280) {
  if (!raw) return "";
  const text = String(raw)
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'")
    .replace(/\s+/g, " ")
    .trim();
  return text.length > maxLen ? text.slice(0, maxLen - 3) + "..." : text;
}

function tsToIso(ts) {
  if (!ts) return null;
  try {
    return new Date(Number(ts) * 1000).toISOString();
  } catch {
    return null;
  }
}

async function postToReceiver(source, payload) {
  const resp = await fetch(`${RECEIVER_URL}/sync`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-MMU-Token": typeof MMU_LOCAL_TOKEN === "string" ? MMU_LOCAL_TOKEN : "",
    },
    body: JSON.stringify({ source, payload }),
  });
  if (!resp.ok) {
    throw new Error(`Receiver HTTP ${resp.status}`);
  }
  return await resp.json();
}

async function moodleAjax(sesskey, calls) {
  const payload = calls.map((c, idx) => ({
    index: idx,
    methodname: c.methodname,
    args: c.args || {},
  }));
  const resp = await fetch(
    `${EBWISE_BASE}/lib/ajax/service.php?sesskey=${encodeURIComponent(sesskey)}`,
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  if (!resp.ok) {
    throw new Error(`eBwise AJAX HTTP ${resp.status}`);
  }
  return await resp.json();
}

async function fetchSesskeyFromDashboard() {
  const resp = await fetch(`${EBWISE_BASE}/my/`, {
    method: "GET",
    credentials: "include",
    redirect: "follow",
  });
  if (!resp.ok || /login\.microsoftonline\.com|\/login\/index\.php/i.test(resp.url)) {
    return null;
  }
  const html = await resp.text();
  const m1 = html.match(/"sesskey"\s*:\s*"([A-Za-z0-9]+)"/);
  if (m1) return m1[1];
  const m2 = html.match(/sesskey=([A-Za-z0-9]+)/);
  return m2 ? m2[1] : null;
}

async function syncEbwiseSilent(providedSesskey = null, { forceNotify = false } = {}) {
  const nowIso = new Date().toISOString();
  let sesskey = providedSesskey;
  if (!sesskey) {
    try {
      sesskey = await fetchSesskeyFromDashboard();
    } catch (err) {
      await chrome.storage.local.set({
        ebwise_status: { status: "error", last_attempt: nowIso, error: String(err) },
      });
      await notifyFailure(
        "ebwise_network",
        "MMU 同步失败（eBwise）",
        `无法访问 eBwise 页面：${String(err).slice(0, 120)}`,
        forceNotify
      );
      return { status: "error", error: String(err) };
    }
  }

  if (!sesskey) {
    await chrome.storage.local.set({
      ebwise_status: { status: "expired", last_attempt: nowIso },
    });
    await notifyFailure(
      "ebwise_expired",
      "MMU 同步失败（eBwise 未登录）",
      "eBwise 登录态已过期或未登录，请打开 eBwise 页面重新登录。",
      forceNotify
    );
    return { status: "expired" };
  }

  const nowTs = Math.floor(Date.now() / 1000);
  const fromTs = nowTs - 7 * 86400;
  const toTs = nowTs + 45 * 86400;

  let responses;
  try {
    responses = await moodleAjax(sesskey, [
      {
        methodname: "core_calendar_get_action_events_by_timesort",
        args: { timesortfrom: fromTs, timesortto: toTs, limitnum: 50 },
      },
      {
        methodname: "core_course_get_enrolled_courses_by_timeline_classification",
        args: { classification: "inprogress", limit: 30, offset: 0, sort: "fullname" },
      },
    ]);
  } catch (err) {
    await chrome.storage.local.set({
      ebwise_status: { status: "error", last_attempt: nowIso, error: String(err) },
    });
    await notifyFailure(
      "ebwise_ajax",
      "MMU 同步失败（eBwise 提取异常）",
      `eBwise 数据接口请求失败：${String(err).slice(0, 120)}`,
      forceNotify
    );
    return { status: "error", error: String(err) };
  }

  const assignments = [];
  if (responses[0] && !responses[0].error) {
    const events = (responses[0].data && responses[0].data.events) || [];
    for (const ev of events) {
      const course = ev.course || {};
      const dueTs = ev.timesort || ev.timestart || null;
      const overdue = Boolean(ev.overdue) || (Boolean(dueTs) && Number(dueTs) < nowTs);
      const action = ev.action || {};
      assignments.push({
        id: ev.id || null,
        course: cleanHtml(course.fullname || course.shortname, 160),
        course_id: course.id || null,
        title: cleanHtml(ev.name, 200),
        module: ev.modulename || ev.eventtype || "",
        due_at: tsToIso(dueTs),
        due_timestamp: dueTs,
        status: overdue ? "overdue" : action.actionable === false ? "submitted_or_closed" : "actionable",
        url: ev.url || "",
      });
    }
  }

  const courses = [];
  const courseMap = {};
  if (responses[1] && !responses[1].error) {
    const rawCourses = (responses[1].data && responses[1].data.courses) || [];
    for (const c of rawCourses) {
      const cname = cleanHtml(c.fullname || c.shortname, 160);
      if (c.id) courseMap[c.id] = cname;
      courses.push({
        id: c.id || null,
        shortname: cleanHtml(c.shortname, 80),
        fullname: cname,
        url: c.viewurl || "",
      });
    }
  }

  const announcements = [];
  const courseIds = Object.keys(courseMap).map(Number);
  if (courseIds.length > 0) {
    try {
      const forumResps = await moodleAjax(sesskey, [
        { methodname: "mod_forum_get_forums_by_courses", args: { courseids: courseIds } },
      ]);
      const forums = (forumResps[0] && !forumResps[0].error && forumResps[0].data) || [];
      const newsForums = forums.filter((f) => f.type === "news" && f.id).slice(0, 15);
      if (newsForums.length > 0) {
        const discResps = await moodleAjax(
          sesskey,
          newsForums.map((f) => ({
            methodname: "mod_forum_get_forum_discussions",
            args: { forumid: Number(f.id), sortorder: 1, page: 0, perpage: 3 },
          }))
        );
        newsForums.forEach((forum, i) => {
          const resp = discResps[i];
          if (!resp || resp.error) return;
          const discussions = (resp.data && resp.data.discussions) || [];
          const cname = courseMap[forum.course] || "";
          for (const d of discussions) {
            const ts = d.timemodified || d.created || null;
            announcements.push({
              id: d.discussion || d.id || null,
              course: cname,
              course_id: forum.course || null,
              title: cleanHtml(d.name || d.subject, 200),
              author: cleanHtml(d.userfullname, 80),
              posted_at: tsToIso(ts),
              timestamp: ts,
              snippet: cleanHtml(d.message, 280),
              url: d.discussion ? `${EBWISE_BASE}/mod/forum/discuss.php?d=${d.discussion}` : "",
            });
          }
        });
        announcements.sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0));
      }
    } catch {
      // Non-fatal: still save assignments and courses
    }
  }

  const payload = {
    status: "ok",
    assignments,
    announcements: announcements.slice(0, 25),
    courses,
  };

  let receiverOk = false;
  try {
    await postToReceiver("ebwise", payload);
    receiverOk = true;
  } catch {
    receiverOk = false;
    await notifyFailure(
      "receiver_down",
      "MMU 同步失败（本地保存失败）",
      "已抓取 eBwise 数据，但无法连接本机接收服务 (127.0.0.1:18765)。",
      forceNotify
    );
  }

  const summary = {
    status: "ok",
    last_synced: nowIso,
    assignments_count: assignments.length,
    announcements_count: Math.min(announcements.length, 25),
    courses_count: courses.length,
    receiver_ok: receiverOk,
  };
  await chrome.storage.local.set({
    ebwise_status: summary,
    ebwise_data: { ...payload, last_synced: nowIso },
    last_ebwise_sync_ms: Date.now(),
  });
  return summary;
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || !msg.type) return;

  if (msg.type === "EBWISE_PAGE_READY") {
    syncEbwiseSilent(msg.sesskey || null)
      .then((res) => sendResponse(res))
      .catch((err) => sendResponse({ status: "error", error: String(err) }));
    return true;
  }

  if (msg.type === "MANUAL_SYNC_EBWISE") {
    syncEbwiseSilent(null, { forceNotify: true })
      .then((res) => sendResponse(res))
      .catch((err) => sendResponse({ status: "error", error: String(err) }));
    return true;
  }

  if (msg.type === "MANUAL_SYNC_CLIC") {
    chrome.tabs.query({ url: "https://clic.mmu.edu.my/*" }, async (tabs) => {
      if (!tabs || tabs.length === 0) {
        await notifyFailure(
          "clic_no_tab",
          "MMU 同步失败（未打开 CLiC 页面）",
          "请先在浏览器中打开并登录 CLiC 课表或出勤页面，再点击同步。",
          true
        );
        sendResponse({ status: "no_tab" });
        return;
      }
      let anyFound = false;
      let anyNeedReload = false;
      for (const tab of tabs) {
        if (!tab.id) continue;
        try {
          const r = await chrome.tabs.sendMessage(tab.id, { type: "SCRAPE_CLIC_NOW" });
          if (r && r.found) anyFound = true;
        } catch {
          anyNeedReload = true;
        }
      }
      if (!anyFound) {
        await notifyFailure(
          "clic_empty",
          anyNeedReload ? "请先刷新 CLiC 网页" : "MMU 同步失败（未在 CLiC 标签页找到课表/出勤）",
          anyNeedReload
            ? "扩展刚重载过，请切换到 CLiC 标签页按 F5 刷新页面，然后再点抓取。"
            : "请在已打开的 CLiC 标签页中进入「课表（View My Classes/Schedule）」或「出勤」页面后刷新一下。",
          true
        );
      }
      sendResponse({ status: anyFound ? "ok" : anyNeedReload ? "need_reload" : "not_found" });
    });
    return true;
  }

  if (msg.type === "CLIC_EXTRACT_FAILED") {
    const nowIso = new Date().toISOString();
    const reason = msg.reason || "未能从页面解析到有效数据";
    chrome.storage.local
      .set({ clic_status: { status: "extract_failed", last_synced: nowIso, reason } })
      .then(() =>
        notifyFailure(
          `clic_${msg.section || "page"}`,
          "MMU 同步失败（CLiC 提取失败）",
          reason
        )
      )
      .then(() => sendResponse({ status: "notified" }));
    return true;
  }

  if (msg.type === "GET_SNAPSHOT") {
    fetch(`${RECEIVER_URL}/snapshot`, {
      method: "GET",
      headers: {
        "X-MMU-Token": typeof MMU_LOCAL_TOKEN === "string" ? MMU_LOCAL_TOKEN : "",
      },
    })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((snap) => sendResponse({ status: "ok", source: "receiver", snapshot: snap }))
      .catch(async () => {
        const cached = await chrome.storage.local.get(["ebwise_data", "clic_data"]);
        sendResponse({
          status: "ok",
          source: "extension_cache",
          snapshot: {
            last_updated:
              (cached.ebwise_data && cached.ebwise_data.last_synced) ||
              (cached.clic_data && cached.clic_data.last_synced) ||
              null,
            ebwise: cached.ebwise_data || {},
            clic: cached.clic_data || {},
          },
        });
      });
    return true;
  }

  if (msg.type === "CLIC_DATA") {
    const nowIso = new Date().toISOString();
    chrome.storage.local.get("clic_data").then(async ({ clic_data }) => {
      const prev = clic_data || { schedule: {}, attendance: {} };
      const mergedClic = {
        status: "ok",
        last_synced: nowIso,
        schedule: msg.payload.schedule || prev.schedule || {},
        attendance: msg.payload.attendance || prev.attendance || {},
      };
      await chrome.storage.local.set({ clic_data: mergedClic });
    });
    postToReceiver("clic", msg.payload)
      .then(async () => {
        const stored = (await chrome.storage.local.get("clic_status")).clic_status || {};
        const updated = {
          status: "ok",
          last_synced: nowIso,
          receiver_ok: true,
          schedule_count:
            msg.payload.schedule
              ? (msg.payload.schedule.classes || []).length || (msg.payload.schedule.table_rows || []).length
              : stored.schedule_count || 0,
          attendance_count:
            msg.payload.attendance
              ? (msg.payload.attendance.records || []).length
              : stored.attendance_count || 0,
        };
        await chrome.storage.local.set({ clic_status: updated });
        sendResponse({ status: "ok" });
      })
      .catch(async (err) => {
        await chrome.storage.local.set({
          clic_status: { status: "receiver_error", last_synced: nowIso, receiver_ok: false },
        });
        await notifyFailure(
          "receiver_down",
          "MMU 同步失败（CLiC 本地保存失败）",
          "已抓取 CLiC 数据，但无法连接本机接收服务 (127.0.0.1:18765)。"
        );
        sendResponse({ status: "error", error: String(err) });
      });
    return true;
  }
});
