const cfg = globalThis.__MMU_OUTLOOK_CFG__;

function emit(obj) {
  console.log("MMU_OUTLOOK_RESULT:" + JSON.stringify(obj));
}

async function runOutlookExtract(page, { isCdp, spaceId, maxMessages, finishPage }) {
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
      rows.push({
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
    if (!cdpSession) {
      throw lastErr || new Error("outlook_tab_not_found");
    }

    await runOutlookExtract(cdpSession.page, {
      isCdp: true,
      spaceId: null,
      maxMessages: Number(cfg.maxMessages) || 30,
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
  const spaces = await listTaskSpaces();
  const entry = spaces.find(
    (s) =>
      (cfg.spaceId !== null && s.id === cfg.spaceId) ||
      (cfg.spaceName && String(s.name || "").includes(cfg.spaceName)),
  );
  if (!entry) {
    emit({ status: "space_not_found" });
  } else {
    const space = await getTaskSpace(entry.id);
    if (space.owner === "user") {
      emit({ status: "user_control", space_id: entry.id });
    } else {
      const pages = await space.pages();
      const allowed = new Set(cfg.allowedOrigins || ["https://outlook.office.com", "https://outlook.cloud.microsoft", "https://outlook.office365.com"]);
      const matching = [];
      for (const p of pages) {
        try {
          const u = new URL(await p.url());
          if (allowed.has(u.origin)) matching.push(p);
        } catch {
          // ignore invalid URLs
        }
      }
      if (matching.length !== 1) {
        emit({ status: matching.length ? "ambiguous_page" : "outlook_tab_not_found", space_id: entry.id });
      } else {
        await runOutlookExtract(matching[0], {
          isCdp: false,
          spaceId: entry.id,
          maxMessages: Number(cfg.maxMessages) || 30,
          finishPage: async () => {
            await space.release?.();
          },
        });
      }
    }
  }
}
