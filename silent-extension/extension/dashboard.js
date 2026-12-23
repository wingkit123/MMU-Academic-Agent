const DAYS = [
  { key: "Monday", zh: "周一" },
  { key: "Tuesday", zh: "周二" },
  { key: "Wednesday", zh: "周三" },
  { key: "Thursday", zh: "周四" },
  { key: "Friday", zh: "周五" },
  { key: "Saturday", zh: "周六" },
  { key: "Sunday", zh: "周日" },
];

let SNAPSHOT = {};
let calYear = new Date().getFullYear();
let calMonth = new Date().getMonth(); // 0-based
let selectedDateKey = toDateKey(new Date());
let selectedWeekday = getTodayWeekdayKey();

function escapeHtml(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toDateKey(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function getTodayWeekdayKey() {
  const idx = (new Date().getDay() + 6) % 7; // 0 = Monday
  return DAYS[idx].key;
}

function fmtDateTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function badgeForAssignment(a) {
  if (a.status === "submitted_or_closed") {
    return { cls: "muted", text: "已提交/关闭" };
  }
  if (!a.due_timestamp) return { cls: "muted", text: a.status || "待定" };
  const diffH = (Number(a.due_timestamp) * 1000 - Date.now()) / 3600000;
  if (diffH < 0) return { cls: "danger", text: `已逾期 ${Math.abs(Math.floor(diffH / 24))} 天` };
  if (diffH <= 48) return { cls: "warn", text: `${Math.max(1, Math.floor(diffH))} 小时内` };
  const days = Math.floor(diffH / 24);
  if (days <= 7) return { cls: "warn", text: `剩余 ${days} 天` };
  return { cls: "ok", text: `剩余 ${days} 天` };
}

function getAssignments() {
  const list = ((SNAPSHOT.ebwise && SNAPSHOT.ebwise.assignments) || []).slice();
  list.sort((a, b) => (a.due_timestamp || 9e12) - (b.due_timestamp || 9e12));
  return list;
}

function getAnnouncements() {
  return (SNAPSHOT.ebwise && SNAPSHOT.ebwise.announcements) || [];
}

function getClasses() {
  const sched = (SNAPSHOT.clic && SNAPSHOT.clic.schedule) || {};
  return {
    term: sched.term || "",
    classes: sched.classes || [],
    tableRows: sched.table_rows || [],
  };
}

function getAttendance() {
  const att = (SNAPSHOT.clic && SNAPSHOT.clic.attendance) || {};
  return {
    term: att.term || "",
    records: att.records || [],
  };
}

function matchDay(classDayText, weekdayKey) {
  return String(classDayText || "").toLowerCase().includes(weekdayKey.toLowerCase());
}

function renderOverview() {
  const todayObj = DAYS.find((d) => d.key === getTodayWeekdayKey());
  document.getElementById("todayLabel").textContent = `${toDateKey(new Date())} ${todayObj ? todayObj.zh : ""}`;

  // Today's classes
  const { classes, tableRows } = getClasses();
  const todayClassesEl = document.getElementById("todayClasses");
  const todayList = classes.filter((c) => matchDay(c.day, getTodayWeekdayKey()));
  if (todayList.length > 0) {
    todayClassesEl.innerHTML = todayList
      .map(
        (c) => `
      <div class="item">
        <div class="item-title">${escapeHtml(c.time)} · ${escapeHtml(c.course_code)} <span class="pill ok">${escapeHtml(c.component)}</span></div>
        <div class="item-meta">教室：${escapeHtml(c.room || "—")} · 状态：${escapeHtml(c.status || "—")}</div>
      </div>`
      )
      .join("");
  } else if (classes.length > 0 || tableRows.length > 0) {
    todayClassesEl.innerHTML = `<div class="empty">今天（${todayObj ? todayObj.zh : ""}）没有排课 🎉</div>`;
  } else {
    todayClassesEl.innerHTML = `<div class="empty">尚未同步课表（在浏览器打开一次 CLiC 课表页即自动抓取）。</div>`;
  }

  // Upcoming assignments
  const assignments = getAssignments();
  document.getElementById("dueCountPill").textContent = `${assignments.length} 项`;
  const assignEl = document.getElementById("upcomingAssignments");
  if (assignments.length === 0) {
    assignEl.innerHTML = `<div class="empty">暂无即将到期的作业（可点击右上角“立即同步 eBwise”）。</div>`;
  } else {
    assignEl.innerHTML = assignments
      .slice(0, 8)
      .map((a) => {
        const b = badgeForAssignment(a);
        const title = a.url
          ? `<a href="${escapeHtml(a.url)}" target="_blank">${escapeHtml(a.title)}</a>`
          : escapeHtml(a.title);
        return `
        <div class="item">
          <div class="item-title">${title} <span class="pill ${b.cls}">${b.text}</span></div>
          <div class="item-meta">${escapeHtml(a.course || "—")} · 截止：${fmtDateTime(a.due_at)}</div>
        </div>`;
      })
      .join("");
  }

  // Attendance overview
  const { records } = getAttendance();
  const attEl = document.getElementById("overviewAttendance");
  const attUrl =
    "https://clic.mmu.edu.my/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_AGSTARTPAGE_NUI.GBL?CONTEXTIDPARAMS=TEMPLATE_ID%3aPTPPNAVCOL&scname=ADMN_ATTENDANCE&PTPPB_GROUPLET_ID=N_SSS_ATTDNCE&CRefName=ADMN_NAVCOLL_7";
  if (records.length === 0) {
    attEl.innerHTML = `<div class="empty">尚未同步出勤率（<a href="${attUrl}" target="_blank" style="color:var(--accent)">点此直达 CLiC 出勤页</a>，打开后自动抓取）。</div>`;
  } else {
    attEl.innerHTML = records.map(renderAttendanceItem).join("");
  }

  // Latest announcements
  const anns = getAnnouncements();
  const annEl = document.getElementById("overviewAnnouncements");
  if (anns.length === 0) {
    annEl.innerHTML = `<div class="empty">暂无课程公告。</div>`;
  } else {
    annEl.innerHTML = anns.slice(0, 5).map(renderAnnouncementItem).join("");
  }
}

function renderAttendanceItem(rec) {
  const pct = typeof rec.percentage === "number" ? rec.percentage : null;
  const low = pct !== null && pct < 80;
  const fields = rec.fields || {};
  const label = Object.values(fields).filter(Boolean).slice(0, 3).join(" · ") || "课程";
  return `
    <div class="item">
      <div class="item-title">${escapeHtml(label)} ${
    pct !== null ? `<span class="pill ${low ? "danger" : "ok"}">${pct}%${low ? " ⚠️" : ""}</span>` : ""
  }</div>
      ${
        pct !== null
          ? `<div class="att-bar-wrap"><div class="att-bar ${low ? "low" : ""}" style="width:${Math.min(100, Math.max(0, pct))}%"></div></div>`
          : ""
      }
    </div>`;
}

function renderAnnouncementItem(ann) {
  const title = ann.url
    ? `<a href="${escapeHtml(ann.url)}" target="_blank">${escapeHtml(ann.title)}</a>`
    : escapeHtml(ann.title);
  return `
    <div class="item">
      <div class="item-title">${title}</div>
      <div class="item-meta">${escapeHtml(ann.course || "未知课程")} · ${fmtDateTime(ann.posted_at)}${
    ann.author ? ` · ${escapeHtml(ann.author)}` : ""
  }</div>
      ${ann.snippet ? `<div class="item-meta" style="margin-top:4px;color:#cbd5e1;">${escapeHtml(ann.snippet)}</div>` : ""}
    </div>`;
}

function renderCalendar() {
  document.getElementById("calMonthTitle").textContent = `${calYear} 年 ${calMonth + 1} 月`;
  const grid = document.getElementById("calGrid");
  const assignments = getAssignments();

  const byDate = {};
  for (const a of assignments) {
    if (!a.due_at) continue;
    const d = new Date(a.due_at);
    if (isNaN(d.getTime())) continue;
    const key = toDateKey(d);
    if (!byDate[key]) byDate[key] = [];
    byDate[key].push(a);
  }

  const dows = ["一", "二", "三", "四", "五", "六", "日"];
  let html = dows.map((w) => `<div class="cal-dow">周${w}</div>`).join("");

  const firstDay = new Date(calYear, calMonth, 1);
  const startOffset = (firstDay.getDay() + 6) % 7;
  const startDate = new Date(calYear, calMonth, 1 - startOffset);
  const todayKey = toDateKey(new Date());

  for (let i = 0; i < 42; i++) {
    const cur = new Date(startDate.getFullYear(), startDate.getMonth(), startDate.getDate() + i);
    const key = toDateKey(cur);
    const items = byDate[key] || [];
    const classes = ["cal-cell"];
    if (cur.getMonth() !== calMonth) classes.push("other-month");
    if (key === todayKey) classes.push("today");
    if (key === selectedDateKey) classes.push("selected");

    const chips = items
      .slice(0, 3)
      .map((a) => {
        const b = badgeForAssignment(a);
        const cls = b.cls === "danger" ? "overdue" : b.cls === "warn" ? "soon" : "";
        return `<div class="cal-chip ${cls}" title="${escapeHtml(a.title)}">${escapeHtml(a.title)}</div>`;
      })
      .join("");
    const extra = items.length > 3 ? `<div class="cal-chip">+${items.length - 3} 更多</div>` : "";

    html += `
      <div class="${classes.join(" ")}" data-date="${key}">
        <div class="cal-day-num">${cur.getDate()}</div>
        ${chips}${extra}
      </div>`;
  }

  grid.innerHTML = html;
  grid.querySelectorAll(".cal-cell").forEach((cell) => {
    cell.addEventListener("click", () => {
      selectedDateKey = cell.getAttribute("data-date");
      renderCalendar();
    });
  });

  // Render selected day details
  document.getElementById("selectedDayTitle").textContent = `${selectedDateKey} 的截止事项`;
  const selItems = byDate[selectedDateKey] || [];
  const selEl = document.getElementById("selectedDayList");
  if (selItems.length === 0) {
    selEl.innerHTML = `<div class="empty">这一天没有作业截止 🎉</div>`;
  } else {
    selEl.innerHTML = selItems
      .map((a) => {
        const b = badgeForAssignment(a);
        const title = a.url
          ? `<a href="${escapeHtml(a.url)}" target="_blank">${escapeHtml(a.title)}</a>`
          : escapeHtml(a.title);
        return `
        <div class="item">
          <div class="item-title">${title} <span class="pill ${b.cls}">${b.text}</span></div>
          <div class="item-meta">${escapeHtml(a.course || "—")} · 截止时间：${fmtDateTime(a.due_at)}</div>
        </div>`;
      })
      .join("");
  }
}

function renderTimetable() {
  const { term, classes, tableRows } = getClasses();
  document.getElementById("termPill").textContent = term || "CLiC 课表";

  const pillsEl = document.getElementById("dayPills");
  pillsEl.innerHTML = DAYS.map((d) => {
    const isToday = d.key === getTodayWeekdayKey();
    const active = d.key === selectedWeekday ? "active" : "";
    return `<button class="${active}" data-day="${d.key}">${d.zh}${isToday ? " (今天)" : ""}</button>`;
  }).join("");

  pillsEl.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedWeekday = btn.getAttribute("data-day");
      renderTimetable();
    });
  });

  const listEl = document.getElementById("dayScheduleList");
  const filtered = classes.filter((c) => matchDay(c.day, selectedWeekday));
  if (filtered.length > 0) {
    listEl.innerHTML = filtered
      .map(
        (c) => `
      <div class="item">
        <div class="item-title">${escapeHtml(c.time)} · ${escapeHtml(c.course_code)} <span class="pill ok">${escapeHtml(c.component)}</span></div>
        <div class="item-meta">${escapeHtml(c.day)} · 教室：${escapeHtml(c.room || "—")} · 状态：${escapeHtml(c.status || "—")}</div>
      </div>`
      )
      .join("");
  } else if (classes.length === 0 && tableRows.length > 0) {
    listEl.innerHTML = tableRows
      .map(
        (r) => `
      <div class="item">
        <div class="item-meta">${Object.entries(r)
          .map(([k, v]) => `<strong>${escapeHtml(k)}</strong>: ${escapeHtml(v)}`)
          .join(" · ")}</div>
      </div>`
      )
      .join("");
  } else if (classes.length === 0) {
    listEl.innerHTML = `<div class="empty">尚未同步 CLiC 课表（在浏览器中打开一次 CLiC 课表页并点开 View My Classes/Schedule 即可自动保存）。</div>`;
  } else {
    const zh = (DAYS.find((d) => d.key === selectedWeekday) || {}).zh || "";
    listEl.innerHTML = `<div class="empty">${zh}没有排课 🎉</div>`;
  }
}

function renderAnnouncementsAndAttendance() {
  const q = (document.getElementById("annSearch").value || "").trim().toLowerCase();
  const anns = getAnnouncements().filter((a) => {
    if (!q) return true;
    return `${a.course} ${a.title} ${a.snippet} ${a.author}`.toLowerCase().includes(q);
  });
  const annEl = document.getElementById("allAnnouncements");
  annEl.innerHTML = anns.length > 0 ? anns.map(renderAnnouncementItem).join("") : `<div class="empty">没有匹配的公告。</div>`;

  const { records } = getAttendance();
  const attEl = document.getElementById("allAttendance");
  const attUrl =
    "https://clic.mmu.edu.my/psc/csprd/EMPLOYEE/SA/c/NUI_FRAMEWORK.PT_AGSTARTPAGE_NUI.GBL?CONTEXTIDPARAMS=TEMPLATE_ID%3aPTPPNAVCOL&scname=ADMN_ATTENDANCE&PTPPB_GROUPLET_ID=N_SSS_ATTDNCE&CRefName=ADMN_NAVCOLL_7";
  attEl.innerHTML =
    records.length > 0
      ? records.map(renderAttendanceItem).join("")
      : `<div class="empty">尚未同步出勤率（<a href="${attUrl}" target="_blank" style="color:var(--accent)">点此直达 CLiC 出勤页</a>，打开后自动抓取）。</div>`;
}

function buildCopyMarkdown() {
  const assignments = getAssignments();
  const anns = getAnnouncements().slice(0, 10);
  const { classes } = getClasses();
  const { records } = getAttendance();
  const lines = [
    `# MMU 学业汇总（${fmtDateTime(SNAPSHOT.last_updated)}）`,
    "",
    "## 近期作业",
    ...(assignments.length
      ? assignments.map((a) => `- [${badgeForAssignment(a).text}] ${a.title}（${a.course}，截止 ${fmtDateTime(a.due_at)}）`)
      : ["- 暂无"]),
    "",
    "## 最新公告",
    ...(anns.length ? anns.map((a) => `- ${a.title}（${a.course}，${fmtDateTime(a.posted_at)}）`) : ["- 暂无"]),
    "",
    "## 出勤率",
    ...(records.length
      ? records.map((r) => `- ${Object.values(r.fields || {}).filter(Boolean).join(" | ")}`)
      : ["- 尚未同步"]),
    "",
    "## 课表",
    ...(classes.length
      ? classes.map((c) => `- ${c.day} ${c.time} ${c.course_code} (${c.component}) @ ${c.room}`)
      : ["- 尚未同步"]),
  ];
  return lines.join("\n");
}

function renderAll() {
  document.getElementById("syncMeta").textContent = SNAPSHOT.last_updated
    ? `最后更新：${fmtDateTime(SNAPSHOT.last_updated)} · 纯本地只读`
    : "尚未同步数据（打开 eBwise / CLiC 或点击右侧立即同步）";
  renderOverview();
  renderCalendar();
  renderTimetable();
  renderAnnouncementsAndAttendance();
}

function safeSendMessage(msg, cb) {
  try {
    chrome.runtime.sendMessage(msg, (resp) => {
      if (chrome.runtime.lastError) {
        if (cb) cb(null);
        return;
      }
      if (cb) cb(resp);
    });
  } catch {
    if (cb) cb(null);
  }
}

async function loadSnapshot() {
  try {
    const resp = await fetch("http://127.0.0.1:18765/snapshot", {
      method: "GET",
      headers: {
        "X-MMU-Token": typeof MMU_LOCAL_TOKEN === "string" ? MMU_LOCAL_TOKEN : "",
      },
    });
    if (resp.ok) {
      SNAPSHOT = (await resp.json()) || {};
      renderAll();
      return;
    }
  } catch {
    // Fallback to extension storage cache
  }
  const cached = await chrome.storage.local.get(["ebwise_data", "clic_data"]);
  SNAPSHOT = {
    last_updated:
      (cached.ebwise_data && cached.ebwise_data.last_synced) ||
      (cached.clic_data && cached.clic_data.last_synced) ||
      null,
    ebwise: cached.ebwise_data || {},
    clic: cached.clic_data || {},
  };
  renderAll();
}

// Tabs
document.querySelectorAll("nav.tabs button").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("nav.tabs button").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.getAttribute("data-tab")}`).classList.add("active");
  });
});

// Calendar nav
document.getElementById("prevMonthBtn").addEventListener("click", () => {
  calMonth--;
  if (calMonth < 0) {
    calMonth = 11;
    calYear--;
  }
  renderCalendar();
});
document.getElementById("nextMonthBtn").addEventListener("click", () => {
  calMonth++;
  if (calMonth > 11) {
    calMonth = 0;
    calYear++;
  }
  renderCalendar();
});
document.getElementById("todayMonthBtn").addEventListener("click", () => {
  const now = new Date();
  calYear = now.getFullYear();
  calMonth = now.getMonth();
  selectedDateKey = toDateKey(now);
  renderCalendar();
});

// Search & top buttons
document.getElementById("annSearch").addEventListener("input", renderAnnouncementsAndAttendance);

document.getElementById("refreshBtn").addEventListener("click", () => {
  const btn = document.getElementById("refreshBtn");
  btn.disabled = true;
  btn.textContent = "同步中...";
  safeSendMessage({ type: "MANUAL_SYNC_EBWISE" }, () => {
    loadSnapshot();
    btn.disabled = false;
    btn.textContent = "🔄 立即同步 eBwise";
  });
});

document.getElementById("copyMdBtn").addEventListener("click", async () => {
  const btn = document.getElementById("copyMdBtn");
  try {
    await navigator.clipboard.writeText(buildCopyMarkdown());
    btn.textContent = "✅ 已复制";
    setTimeout(() => (btn.textContent = "📋 复制 Markdown 汇总"), 1800);
  } catch {
    btn.textContent = "❌ 复制失败";
    setTimeout(() => (btn.textContent = "📋 复制 Markdown 汇总"), 1800);
  }
});

loadSnapshot();
