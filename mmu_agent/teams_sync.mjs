const cfg = globalThis.__MMU_TEAMS_CFG__;

function emit(obj) {
  console.log("MMU_TEAMS_RESULT:" + JSON.stringify(obj));
}

async function extractCurrentView(page, maxItems) {
  return page.evaluate((limit) => {
    const href = location.href || "";
    const title = document.title || "";
    const bodyExcerpt = (document.body?.innerText || "").slice(0, 1200);
    const loginRe = /(login\.microsoftonline\.com|login\.live\.com|login\.windows\.net|\/adfs\/)/i;
    if (loginRe.test(href)) {
      return { status: "teams_login_required", url: href, title, body_excerpt: bodyExcerpt };
    }

    const clean = (s) => String(s || "").replace(/[\uE000-\uF8FF]/g, " ").replace(/\s+/g, " ").trim();
    const firstText = (selectors, root = document) => {
      for (const sel of selectors) {
        const el = root.querySelector(sel);
        const txt = clean(el?.innerText || el?.textContent || "");
        if (txt) return txt;
      }
      return "";
    };

    let teamName = firstText([
      '[data-tid="channel-header-team-name"]',
      '[data-tid="team-name"]',
      '[data-tid="entity-header-subtitle"]',
    ]);
    let channelName = firstText([
      '[data-tid="channelTitle-text"]',
      '[data-tid="channel-header-title"]',
      '[data-tid="channel-name"]',
      'main h1',
      '[role="main"] h1',
    ]);
    // New Teams Web puts "Teams and Channels | <Team> | <Channel> | Microsoft Teams" in document.title
    const titleParts = title.split("|").map((s) => clean(s)).filter(Boolean);
    if (!teamName && titleParts.length >= 4 && /teams/i.test(titleParts[titleParts.length - 1])) {
      teamName = titleParts[1];
      if (!channelName) channelName = titleParts[2];
    }

    const items = [];
    const seen = new Set();
    const pushItem = (item) => {
      if (items.length >= limit) return;
      const key = item.item_id || `${item.kind}|${item.title}|${item.timestamp}|${item.due_at}`;
      if (seen.has(key)) return;
      seen.add(key);
      items.push(item);
    };

    // 1. Course channel posts & announcements (strictly excluding 1:1 private chats)
    const postNodes = [
      ...document.querySelectorAll('[data-tid="channel-pane-message"]'),
      ...document.querySelectorAll('[data-tid="channel-replies-pane"] [data-tid="messageBodyContent"]'),
      ...document.querySelectorAll('[role="listitem"][data-tid*="channel-message"]'),
      ...document.querySelectorAll('[data-tid="announcement-banner"]'),
    ];
    for (const node of postNodes) {
      if (items.length >= limit) break;
      const container = node.closest('[data-tid="channel-pane-message"], [role="listitem"], article') || node;
      if (container.querySelector('[data-tid="message-tombstone"]')) continue;
      const author = firstText([
        '[data-tid="message-author-name"]',
        '[data-tid="post-author"]',
        '[data-tid="post-message-subheader"] span',
        '[data-tid="post-message-subheader"]',
      ], container);
      const timeNode = container.querySelector('time, [data-tid="timestamp"], [data-tid="message-timestamp"]');
      const timestamp = clean(timeNode?.getAttribute("datetime") || timeNode?.getAttribute("title") || timeNode?.innerText || "");
      const heading = firstText([
        '[data-tid="announcement-header-box"]',
        '[data-tid="announcement-header"]',
        '[data-tid="subject-line"]',
        'h2',
        'h3',
      ], container);
      const body = firstText(['[data-tid="message-body"]', '[data-tid="messageBodyContent"]'], container) || clean(container.innerText);
      if (!heading && !body) continue;
      pushItem({
        item_id: container.getAttribute("data-mid") || container.getAttribute("id") || "",
        kind: "channel_post",
        team_name: teamName,
        channel_name: channelName,
        author,
        title: heading || body.slice(0, 140),
        timestamp,
        due_at: "",
        preview: body.slice(0, 400),
        web_link: href,
      });
    }

    // 2. Teams Assignments cards
    const assignmentNodes = [
      ...document.querySelectorAll('[data-tid*="assignment-card"]'),
      ...document.querySelectorAll('[data-tid*="assignment-list-item"]'),
      ...document.querySelectorAll('[role="listitem"][aria-label*="Due" i]'),
    ];
    for (const node of assignmentNodes) {
      if (items.length >= limit) break;
      const text = clean(node.innerText || node.getAttribute("aria-label") || "");
      if (!text) continue;
      const aTitle = firstText(['[data-tid*="assignment-title"]', 'h3', 'h4', 'strong'], node) || text.slice(0, 140);
      const aCourse = firstText(['[data-tid*="class-name"]', '[data-tid*="course-name"]'], node) || teamName;
      const dueMatch = text.match(/Due\s+([^|\n]{3,60})/i);
      const dueAt = firstText(['[data-tid*="due-date"]', 'time'], node) || (dueMatch ? clean(dueMatch[1]) : "");
      pushItem({
        item_id: node.getAttribute("data-assignment-id") || node.getAttribute("id") || "",
        kind: "assignment",
        team_name: aCourse,
        channel_name: "Assignments",
        author: "",
        title: aTitle,
        timestamp: "",
        due_at: dueAt,
        preview: text.slice(0, 400),
        web_link: href,
      });
    }

    // 3. Online class meetings / calendar items
    const meetingNodes = [
      ...document.querySelectorAll('[data-tid*="calendar-event"]'),
      ...document.querySelectorAll('[data-tid*="meeting-card"]'),
      ...document.querySelectorAll('[role="button"][aria-label*="meeting" i]'),
    ];
    for (const node of meetingNodes) {
      if (items.length >= limit) break;
      const aria = clean(node.getAttribute("aria-label") || "");
      const text = clean(node.innerText || aria);
      if (!text) continue;
      const mTitle = firstText(['[data-tid*="event-subject"]', 'h3', 'strong'], node) || text.slice(0, 140);
      const timeNode = node.querySelector('time, [data-tid*="event-time"]');
      const timestamp = clean(timeNode?.getAttribute("datetime") || timeNode?.innerText || "");
      pushItem({
        item_id: node.getAttribute("data-event-id") || node.getAttribute("id") || "",
        kind: "meeting",
        team_name: teamName,
        channel_name: "Calendar",
        author: "",
        title: mTitle,
        timestamp,
        due_at: "",
        preview: (aria || text).slice(0, 400),
        web_link: href,
      });
    }

    // Privacy guard: refuse private 1:1 / group chat views when no course/assignment/calendar items are present
    const isPrivateChatUrl = /(?:#\/conversations|\/chat\/|app=chat)/i.test(href);
    const hasPrivateChatPane = Boolean(document.querySelector('[data-tid="chat-pane-list"], [data-tid="chat-header-title"]'));
    if (!items.length && (isPrivateChatUrl || (hasPrivateChatPane && !teamName))) {
      return {
        status: "teams_private_chat_excluded",
        url: href,
        origin: location.origin,
        title,
        body_excerpt: bodyExcerpt,
      };
    }

    return {
      status: "ok",
      url: href,
      origin: location.origin,
      title,
      body_excerpt: bodyExcerpt,
      items,
    };
  }, maxItems);
}

async function listGridTeamCards(page, maxTeams = 6) {
  return page.evaluate((limit) => {
    const grid = document.querySelector('[data-tid="teams-grid-view"]');
    if (!grid) return [];
    const panels = [
      document.querySelector('[data-tid="ClassTeamsSection-panel"]'),
      document.querySelector('[data-tid="OtherTeamsSection-panel"]'),
    ].filter(Boolean);
    const roots = panels.length ? panels : [grid];
    const seen = new Set();
    const cards = [];
    for (const root of roots) {
      for (const el of root.querySelectorAll('[data-tid$="-team-card"]')) {
        if (cards.length >= limit) return cards;
        const tid = el.getAttribute("data-tid") || "";
        if (!tid || seen.has(tid)) continue;
        seen.add(tid);
        cards.push({
          tid,
          name: (el.innerText || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim(),
        });
      }
    }
    return cards;
  }, maxTeams);
}

async function runTeamsExtract(page, { isCdp, spaceId, maxItems, maxTeams = 6, finishPage }) {
  let result = await extractCurrentView(page, maxItems);

  // When resting on the Teams grid overview (All Teams), automatically poll visible course/other teams read-only.
  if (result.status === "ok" && !result.items.length) {
    const cards = await listGridTeamCards(page, maxTeams);
    if (cards.length) {
      const combined = [];
      const seen = new Set();
      const polledTeams = [];
      for (const card of cards) {
        if (combined.length >= maxItems) break;
        const cardLoc = page.locator(`[data-tid="${card.tid.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"]`).first();
        if (!(await cardLoc.count())) continue;
        await cardLoc.click();
        try {
          await page.waitForSelector('[data-tid="channel-pane-message"], [data-tid="channelTitle-text"]', { timeout: 5000 });
        } catch {
          // Channel may have no posts yet; continue with whatever rendered.
        }
        await page.waitForTimeout(800);
        const snap = await extractCurrentView(page, Math.max(1, maxItems - combined.length));
        if (snap.status === "teams_login_required") {
          result = snap;
          break;
        }
        polledTeams.push(card.name || card.tid);
        for (const item of snap.items || []) {
          if (combined.length >= maxItems) break;
          const fixed = { ...item, team_name: item.team_name || card.name };
          const key = fixed.item_id || `${fixed.kind}|${fixed.team_name}|${fixed.title}|${fixed.timestamp}`;
          if (seen.has(key)) continue;
          seen.add(key);
          combined.push(fixed);
        }
        const backBtn = page
          .locator('button[aria-label*="All teams" i], [data-tid="app-layout-area--mid-nav"] button, [data-tid="app-layout-area--mid-nav"] a')
          .filter({ hasText: /all teams/i })
          .first();
        const fallbackBack = (await backBtn.count())
          ? backBtn
          : page.locator('button[aria-label="Back to All teams"]').first();
        if (await fallbackBack.count()) {
          await fallbackBack.click();
          try {
            await page.waitForSelector('[data-tid="teams-grid-view"]', { timeout: 4000 });
          } catch {
            break;
          }
          await page.waitForTimeout(400);
        } else {
          break;
        }
      }
      if (result.status === "ok") {
        result = { ...result, items: combined, teams_polled: polledTeams };
      }
    }
  }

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
      : ["https://teams.cloud.microsoft", "https://teams.microsoft.com"];

    let lastErr = null;
    for (const origin of origins) {
      try {
        cdpSession = await acquireCdpPage({
          cdpUrl: cfg.cdpUrl,
          origin,
          notFoundError: "teams_tab_not_found",
        });
        break;
      } catch (err) {
        if (err?.message === "teams_tab_not_found") {
          lastErr = err;
          continue;
        }
        throw err;
      }
    }
    if (!cdpSession) {
      throw lastErr || new Error("teams_tab_not_found");
    }

    await runTeamsExtract(cdpSession.page, {
      isCdp: true,
      spaceId: null,
      maxItems: Number(cfg.maxItems) || 30,
      finishPage: async () => {
        await cdpSession.verifyControl();
      },
    });
  } catch (err) {
    const known = new Set([
      "teams_tab_not_found",
      "teams_login_required",
      "teams_private_chat_excluded",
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
      const allowed = new Set(cfg.allowedOrigins || ["https://teams.cloud.microsoft", "https://teams.microsoft.com"]);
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
        emit({ status: matching.length ? "ambiguous_page" : "teams_tab_not_found", space_id: entry.id });
      } else {
        await runTeamsExtract(matching[0], {
          isCdp: false,
          spaceId: entry.id,
          maxItems: Number(cfg.maxItems) || 30,
          finishPage: async () => {
            await space.release?.();
          },
        });
      }
    }
  }
}
