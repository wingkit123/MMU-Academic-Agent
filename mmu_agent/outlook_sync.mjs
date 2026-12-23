const cfg = globalThis.__MMU_OUTLOOK_CFG__;

function emit(obj) {
  console.log("MMU_OUTLOOK_RESULT:" + JSON.stringify(obj));
}

async function runOutlookExtract(page, { isCdp, spaceId, maxMessages, finishPage, allowedOrigins = [], meetingLinkScan = null }) {
  const result = await page.evaluate((limit) => {
    const href = location.href || "";
    const title = document.title || "";
    const bodyExcerpt = (document.body?.innerText || "").slice(0, 1200);
    const loginRe = /(login\.microsoftonline\.com|login\.live\.com|login\.windows\.net|\/adfs\/)/i;
    if (loginRe.test(href)) {
      return { status: "outlook_login_required", url: href, title, body_excerpt: bodyExcerpt };
    }

    const candidates = [
      ...document.querySelectorAll('[role="option"][data-convid]'),
      ...document.querySelectorAll('[role="listbox"] [role="option"]'),
    ];
    const seenEl = new Set();
    const rows = [];
    for (const el of candidates) {
      if (rows.length >= limit) break;
      if (seenEl.has(el)) continue;
      seenEl.add(el);
      const aria = (el.getAttribute("aria-label") || "").trim();
      const text = (el.innerText || "").trim();
      if (!aria && !text) continue;
      const lines = text
        .split(/\r?\n/)
        .map((s) => s.replace(/[\uE000-\uF8FF]/g, "").trim())
        .filter(Boolean);
      const unreadFlag = /^(?:(?:已折叠|折叠|Collapsed|Pinned|已固定|带附件|Has attachments|Flagged|已标记|Replied|已答复|Forwarded|已转发)\s+)*(?:Unread\b|未读|未讀)/i.test(
        aria,
      );
      const senderNode = el.querySelector('span[title*="@"], span[title]');
      const senderTitle = senderNode?.getAttribute("title") || "";
      const emailMatch = senderTitle.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/);
      const senderName = (senderNode?.textContent || lines[0] || "").trim();
      const timeNode = el.querySelector("time, span[title*=':'], [title*=':'], span[aria-label*=':']");
      const timeText = (timeNode?.textContent || "").trim();
      const receivedAt = (timeNode?.getAttribute("datetime") || timeNode?.getAttribute("title") || timeText || "").trim();

      let startIdx = 0;
      if (senderName) {
        const senderIdx = lines.findIndex((ln) => ln === senderName);
        if (senderIdx >= 0) {
          startIdx = senderIdx + 1;
        } else if (lines.length >= 3 && /^[A-Z0-9]{1,3}$/.test(lines[0])) {
          startIdx = 1;
        }
      }
      const rest = lines.slice(startIdx);
      const timeIdx = timeText ? rest.findIndex((ln) => ln === timeText) : -1;
      let subject = "";
      let preview = "";
      if (timeIdx >= 1) {
        subject = rest.slice(0, timeIdx).join(" ").trim();
        preview = rest.slice(timeIdx + 1).join(" ").trim();
      } else {
        subject = (rest[0] || aria.slice(0, 160) || "").trim();
        preview = rest.slice(1).join(" ").trim();
      }
      // Labels of row quick-action buttons (e.g. "Mark as unread"); used only as read evidence, stripped before emit.
      // is_read is the list state before any meeting-link scan opens the message.
      const actionLabels = [];
      for (const btn of el.querySelectorAll('button[title], button[aria-label], [role="button"][title], [role="button"][aria-label]')) {
        if (actionLabels.length >= 30) break;
        for (const attr of ["title", "aria-label"]) {
          const v = (btn.getAttribute(attr) || "").trim().slice(0, 80);
          if (v) actionLabels.push(v);
        }
      }
      rows.push({
        _convid: el.getAttribute("data-convid") || "",
        _aria: aria.slice(0, 400),
        _action_labels: actionLabels,
        _unread_flag: unreadFlag,
        message_id: el.getAttribute("data-convid") || el.getAttribute("id") || "",
        sender_name: senderName,
        sender_email: emailMatch ? emailMatch[0] : "",
        subject,
        received_at: receivedAt,
        is_read: !unreadFlag,
        folder: "Inbox",
        preview,
        web_link: href,
      });
    }

    return {
      status: "ok",
      url: href,
      origin: location.origin,
      title,
      body_excerpt: bodyExcerpt,
      messages: rows,
    };
  }, maxMessages);

  if (result?.status === "ok" && Array.isArray(result.messages)) {
    // Bounded meeting-link capture (outlook_meeting_links.mjs): confirmed-read academic rows plus a few
    // confirmed-unread academic rows with a meeting hint are opened in one temporary same-origin tab.
    // Opening an unread row may mark it read; is_read stays the value observed in the list above.
    // Unknown read state and unrelated unread mail are never opened. Any failure leaves preview-only rows.
    let links = null;
    try {
      links = await import(new URL("./outlook_meeting_links.mjs", import.meta.url).href);
    } catch (_) {
      links = null;
    }
    if (links) {
      for (const row of result.messages) {
        row._read_evidence = links.classifyReadEvidence({
          ariaLabel: row._aria,
          actionLabels: row._action_labels,
          unreadFlag: row._unread_flag,
        });
      }
      const summary = await links.enrichMeetingLinks({
        page,
        rows: result.messages,
        origin: result.origin,
        allowedOrigins,
        scanConfig: isCdp ? meetingLinkScan : { enabled: false },
      });
      result.meeting_link_scan = summary;
    } else {
      for (const row of result.messages) {
        for (const key of Object.keys(row)) if (key.startsWith("_")) delete row[key];
      }
    }
  }

  // Temporary tab (if any) is already closed here, so session verification sees the original tab only.
  await finishPage();
  emit({
    ...result,
    browser_backend: isCdp ? "cdp" : "ego",
    ...(spaceId != null ? { space_id: spaceId } : {}),
  });
}

if (!cfg) {
  emit({ status: "missing_config" });
} else if (cfg.browserBackend === "cdp") {
  let cdpSession = null;
  try {
    const adapterUri = cfg.cdpAdapterUri || new URL("./browser_cdp.mjs", import.meta.url).href;
    const { acquireCdpPage } = await import(adapterUri);
    const origins = Array.isArray(cfg.allowedOrigins) && cfg.allowedOrigins.length
      ? cfg.allowedOrigins
      : ["https://outlook.office.com", "https://outlook.cloud.microsoft", "https://outlook.office365.com"];

    let lastErr = null;
    for (const origin of origins) {
      try {
        cdpSession = await acquireCdpPage({
          cdpUrl: cfg.cdpUrl,
          origin,
          notFoundError: "outlook_tab_not_found",
        });
        break;
      } catch (err) {
        if (err?.message === "outlook_tab_not_found") {
          lastErr = err;
          continue;
        }
        throw err;
      }
    }
    if (!cdpSession && origins.length) {
      cdpSession = await acquireCdpPage({
        cdpUrl: cfg.cdpUrl,
        origin: origins[0],
        openUrl: `${origins[0]}/mail/`,
        notFoundError: "outlook_tab_not_found",
        timeoutMs: 15000,
      });
    }
    if (!cdpSession) {
      throw lastErr || new Error("outlook_tab_not_found");
    }
    if (cdpSession.createdPage && typeof cdpSession.page.waitForSelector === "function") {
      try {
        await cdpSession.page.waitForSelector('[role="option"][data-convid], [role="listbox"] [role="option"]', { timeout: 8000 });
      } catch (_) {
        // Proceed even if inbox is empty or slow to render.
      }
    }

    await runOutlookExtract(cdpSession.page, {
      isCdp: true,
      spaceId: null,
      maxMessages: Number(cfg.maxMessages) || 30,
      allowedOrigins: origins,
      meetingLinkScan: cfg.meetingLinkScan || null,
      finishPage: async () => {
        await cdpSession.verifyControl();
      },
    });
  } catch (err) {
    const known = new Set([
      "outlook_tab_not_found",
      "outlook_login_required",
      "ambiguous_page",
      "cdp_unavailable",
      "invalid_cdp_url",
      "browser_dependency_missing",
      "session_changed",
    ]);
    emit({ status: known.has(err?.message) ? err.message : "cdp_unavailable" });
  } finally {
    if (cdpSession) await cdpSession.close();
  }
} else {
  emit({ status: "cdp_only" });
}
