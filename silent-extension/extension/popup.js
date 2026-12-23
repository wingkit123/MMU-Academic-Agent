function fmtTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

async function checkReceiver() {
  const el = document.getElementById("receiverStatus");
  try {
    const resp = await fetch("http://127.0.0.1:18765/health");
    if (resp.ok) {
      el.innerHTML = '<span class="ok">在线（已连接 snapshot.json）</span>';
      return;
    }
  } catch {}
  el.innerHTML = '<span class="err">未连接（请运行 setup_autostart.ps1）</span>';
}

async function renderStatus() {
  const { ebwise_status, clic_status } = await chrome.storage.local.get(["ebwise_status", "clic_status"]);

  const ebEl = document.getElementById("ebwiseStatus");
  if (ebwise_status) {
    if (ebwise_status.status === "ok") {
      ebEl.innerHTML = `<span class="ok">已同步</span> · ${fmtTime(ebwise_status.last_synced)}<br>作业 ${ebwise_status.assignments_count || 0} 项 · 公告 ${ebwise_status.announcements_count || 0} 条 · 课程 ${ebwise_status.courses_count || 0} 门`;
    } else if (ebwise_status.status === "expired") {
      ebEl.innerHTML = `<span class="warn">未登录或已过期</span>（打开 eBwise 登录后自动同步）`;
    } else if (ebwise_status.status === "error") {
      ebEl.innerHTML = `<span class="err">提取失败</span> · ${fmtTime(ebwise_status.last_attempt)}<br>${ebwise_status.error || "未知错误"}`;
    }
  }

  const clEl = document.getElementById("clicStatus");
  if (clic_status) {
    if (clic_status.status === "ok") {
      clEl.innerHTML = `<span class="ok">已同步</span> · ${fmtTime(clic_status.last_synced)}<br>课表 ${clic_status.schedule_count || 0} 节 · 出勤 ${clic_status.attendance_count || 0} 门`;
    } else if (clic_status.status === "extract_failed") {
      clEl.innerHTML = `<span class="err">提取失败</span> · ${fmtTime(clic_status.last_synced)}<br>${clic_status.reason || "未能解析表格"}`;
    } else {
      clEl.innerHTML = `<span class="err">写入失败</span>（请检查本地接收服务）`;
    }
  }
}

document.getElementById("openDashBtn").addEventListener("click", () => {
  chrome.tabs.create({ url: chrome.runtime.getURL("dashboard.html") });
});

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

document.getElementById("syncBtn").addEventListener("click", () => {
  const btn = document.getElementById("syncBtn");
  btn.disabled = true;
  btn.textContent = "同步中...";
  safeSendMessage({ type: "MANUAL_SYNC_EBWISE" }, async () => {
    await renderStatus();
    await checkReceiver();
    btn.disabled = false;
    btn.textContent = "🔄 立即静默同步 eBwise";
  });
});

document.getElementById("syncClicBtn").addEventListener("click", () => {
  const btn = document.getElementById("syncClicBtn");
  btn.disabled = true;
  btn.textContent = "抓取中...";
  safeSendMessage({ type: "MANUAL_SYNC_CLIC" }, async () => {
    setTimeout(async () => {
      await renderStatus();
      await checkReceiver();
      btn.disabled = false;
      btn.textContent = "🔄 抓取当前已打开的 CLiC 页面";
    }, 600);
  });
});

checkReceiver();
renderStatus();
