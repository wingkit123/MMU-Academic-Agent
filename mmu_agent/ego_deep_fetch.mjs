export async function runDeepFetch({origin, localSession, op, forumModuleId = null, discussionId = null,
  assignmentId = null, quizId = null, maxDiscussions = 15}) {
  if (location.origin !== origin || location.protocol !== "https:") return {error:"origin_mismatch"};
  const key = globalThis.M?.cfg?.sesskey;
  if (typeof key !== "string" || !key || document.body?.classList?.contains("notloggedin")) return {error:"login_required"};
  const stable = () => location.origin === origin && location.protocol === "https:" && globalThis.M?.cfg?.sesskey === key &&
    (!localSession || globalThis[Symbol.for(localSession)]?.());
  if (!stable()) return {error:"session_changed"};

  const encodedKey = encodeURIComponent(key);
  const secrets = [...new Set([key, encodedKey, encodedKey.replace(/%[0-9A-F]{2}/g, x => x.toLowerCase())])];
  function redact(text) {
    if (typeof text !== "string") return "";
    let out = text;
    for (const s of secrets) out = out.split(s).join("[redacted]");
    return out.replace(/([?&](?:sesskey|token|wstoken|password)=)[^&#\s"']+/gi, "$1[redacted]");
  }

  function positiveId(value) {
    return typeof value === "string" && /^[1-9][0-9]{0,9}$/.test(value) && Number(value) <= 2147483647 ? Number(value) : null;
  }

  function cleanHtml(element, maxLen = 40000) {
    if (!element) return "";
    const copy = element.cloneNode(true);
    for (const bad of copy.querySelectorAll('script, style, template, iframe, form, input, textarea, select, button, [hidden], [aria-hidden="true" i], .d-none, .hidden, .sr-only, .visually-hidden')) {
      bad.remove();
    }
    const walker = document.createTreeWalker(copy, NodeFilter.SHOW_COMMENT);
    const comments = [];
    while (walker.nextNode()) comments.push(walker.currentNode);
    for (const c of comments) c.remove();
    for (const node of [copy, ...copy.querySelectorAll("*")]) {
      const href = node.tagName === "A" ? node.getAttribute("href") : null;
      const start = node.tagName === "OL" ? node.getAttribute("start") : null;
      for (const attr of [...node.attributes]) node.removeAttribute(attr.name);
      if (href) {
        try {
          const u = new URL(href, origin);
          if ((u.protocol === "https:" || u.protocol === "http:") && !u.username && !u.password) {
            node.setAttribute("href", redact(u.href));
          }
        } catch (_) {}
      }
      if (/^[1-9][0-9]{0,3}$/.test(start || "")) node.setAttribute("start", start);
    }
    const html = redact(copy.innerHTML.trim());
    return html.length > maxLen ? html.slice(0, maxLen) : html;
  }

  function extractAttachments(root) {
    if (!root) return [];
    const links = new Map();
    for (const a of root.querySelectorAll("a[href]")) {
      try {
        const u = new URL(a.getAttribute("href"), origin);
        if (u.origin !== origin || u.username || u.password || u.hash || u.href.length > 2048) continue;
        if (!u.pathname.startsWith("/pluginfile.php")) continue;
        u.searchParams.delete("forcedownload");
        const href = redact(u.href);
        if (links.size >= 30 && !links.has(href)) break;
        const label = redact((a.textContent || "").trim().replace(/\s+/g, " ").slice(0, 250)) || "attachment";
        links.set(href, {label, source_url: href});
      } catch (_) {}
    }
    return [...links.values()];
  }

  async function fetchHtml(pathAndQuery) {
    const target = new URL(pathAndQuery, origin);
    if (target.origin !== origin) return {error:"origin_mismatch"};
    let res;
    try {
      res = await fetch(target.href, {credentials:"same-origin", cache:"no-store", redirect:"manual", signal:AbortSignal.timeout(15000)});
      if (!stable()) return {error:"session_changed"};
      if (res.type === "opaqueredirect" || res.status === 401 || res.status === 403) return {error:"login_required", http_status:res.status || undefined};
      if (res.status === 429) return {error:"rate_limited", http_status:429};
      if (!res.ok) return {error:"moodle_error", http_status:res.status};
      if (!/^text\/html(?:;|$)/i.test(res.headers.get("content-type") || "")) return {error:"invalid_response", http_status:res.status};
      const reader = res.body?.getReader();
      if (!reader) return {error:"invalid_response"};
      const decoder = new TextDecoder();
      let bytes = 0, html = "";
      for (;;) {
        const {done, value} = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        if (bytes > 2_500_000) {
          await reader.cancel().catch(() => {});
          return {error:"invalid_response"};
        }
        html += decoder.decode(value, {stream:true});
      }
      html += decoder.decode();
      if (!stable()) return {error:"session_changed"};
      const bodyMatch = /<body\b[^>]*>/i.exec(html);
      const bodyTag = bodyMatch ? bodyMatch[0] : "";
      if (/\bnotloggedin\b/i.test(bodyTag)) return {error:"login_required"};
      const template = document.createElement("template");
      template.innerHTML = html;
      return {doc: template.content, bodyTag};
    } catch (err) {
      return {
        error:"request_failed",
        http_status:res?.status,
        transport:{stage:"deep_fetch_html", op, reason:typeof err?.name === "string" ? err.name : "error", http_status:res?.status},
      };
    }
  }

  function parseTimestamp(node) {
    if (!node) return null;
    const dataTs = node.getAttribute?.("data-timestamp") || node.querySelector?.("[data-timestamp]")?.getAttribute("data-timestamp");
    if (dataTs && /^[1-9][0-9]{8,10}$/.test(dataTs)) return Number(dataTs);
    const timeEl = node.tagName === "TIME" ? node : node.querySelector?.("time[datetime]");
    const dt = timeEl?.getAttribute("datetime");
    if (dt) {
      const ms = Date.parse(dt);
      if (Number.isFinite(ms) && ms > 0) return Math.floor(ms / 1000);
    }
    return null;
  }

  if (op === "forum_discussions") {
    if (!Number.isSafeInteger(forumModuleId) || forumModuleId <= 0) return {error:"invalid_arguments"};
    const fetched = await fetchHtml(`/mod/forum/view.php?id=${forumModuleId}`);
    if (fetched.error) return fetched;
    const {doc, bodyTag} = fetched;
    const isNewsForum = /\bforumtype-news\b/i.test(bodyTag) || !!doc.querySelector(".forumtype-news");
    const main = doc.querySelector("#region-main") || doc;
    const discussions = [];
    const seen = new Set();
    const cap = Math.max(1, Math.min(30, Number(maxDiscussions) || 15));

    // Standard Moodle 4.x discussion rows
    const rows = [...main.querySelectorAll("tr.discussion, [data-region='discussion-list-item']")];
    for (const row of rows) {
      if (discussions.length >= cap) break;
      const link = [...row.querySelectorAll("a[href*='/mod/forum/discuss.php']")].find(a => {
        try {
          const u = new URL(a.getAttribute("href"), origin);
          return u.origin === origin && u.pathname === "/mod/forum/discuss.php" && positiveId(u.searchParams.get("d"));
        } catch (_) { return false; }
      });
      if (!link) continue;
      const u = new URL(link.getAttribute("href"), origin);
      const id = positiveId(u.searchParams.get("d"));
      if (!id || seen.has(id)) continue;
      seen.add(id);
      const title = redact((link.getAttribute("title") || link.textContent || "").trim().replace(/\s+/g, " ").slice(0, 300));
      const authorEl = row.querySelector("td.author .author-info div, td.author a, .author-info");
      const author = redact((authorEl?.textContent || "").trim().replace(/\s+/g, " ").slice(0, 150));
      const times = [...row.querySelectorAll("time[datetime], [data-timestamp]")].map(parseTimestamp).filter(Boolean);
      const modifiedAt = times.length ? Math.max(...times) : null;
      const createdAt = times.length ? Math.min(...times) : null;
      const pinned = !!row.querySelector(".pinned, [title*='Pinned' i], .fa-map-pin");
      discussions.push({
        discussion_id: id,
        title: title || `Discussion ${id}`,
        author,
        created_at: createdAt,
        modified_at: modifiedAt,
        pinned,
        source_url: `${origin}/mod/forum/discuss.php?d=${id}`,
      });
    }

    // Fallback: direct discussion links in #region-main if theme uses non-standard markup
    if (!discussions.length) {
      for (const link of main.querySelectorAll("a[href*='/mod/forum/discuss.php']")) {
        if (discussions.length >= cap) break;
        try {
          const u = new URL(link.getAttribute("href"), origin);
          if (u.origin !== origin || u.pathname !== "/mod/forum/discuss.php") continue;
          const id = positiveId(u.searchParams.get("d"));
          if (!id || seen.has(id)) continue;
          const title = redact((link.textContent || "").trim().replace(/\s+/g, " ").slice(0, 300));
          if (!title) continue;
          seen.add(id);
          discussions.push({
            discussion_id: id,
            title,
            author: "",
            created_at: null,
            modified_at: null,
            pinned: false,
            source_url: `${origin}/mod/forum/discuss.php?d=${id}`,
          });
        } catch (_) {}
      }
    }
    const introEl = doc.querySelector("#intro, .activity-description");
    const introHtml = introEl ? String(introEl.innerHTML || "").slice(0, 12000) : "";
    return {data: {forum_module_id: forumModuleId, is_news_forum: isNewsForum, intro_html: introHtml, discussions}};
  }

  if (op === "discussion_post") {
    if (!Number.isSafeInteger(discussionId) || discussionId <= 0) return {error:"invalid_arguments"};
    // 1. Try official read-only Moodle browser AJAX first
    try {
      const endpoint = new URL("/lib/ajax/service.php", origin);
      endpoint.searchParams.set("sesskey", key);
      endpoint.searchParams.set("info", "mod_forum_get_discussion_posts");
      const res = await fetch(endpoint, {
        method: "POST", credentials: "same-origin", redirect: "error", signal: AbortSignal.timeout(10000),
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify([{index: 0, methodname: "mod_forum_get_discussion_posts", args: {discussionid: discussionId, sortby: "created", sortdirection: "ASC"}}]),
      });
      if (!stable()) return {error:"session_changed"};
      if (res.status === 429) return {error:"rate_limited"};
      if (res.status === 401 || res.status === 403) return {error:"login_required"};
      if (res.ok) {
        const env = await res.json();
        if (!stable()) return {error:"session_changed"};
        const code = String(env?.[0]?.exception?.errorcode || "").toLowerCase();
        if (["invalidsesskey", "requireloginerror", "notloggedin", "invalidsession", "servicerequireslogin"].includes(code)) {
          return {error:"login_required"};
        }
        if (Array.isArray(env) && env.length === 1 && env[0]?.error === false && Array.isArray(env[0]?.data?.posts) && env[0].data.posts.length) {
          const posts = env[0].data.posts;
          const root = posts.find(p => p.hasparent === false || p.parentid === 0) || posts[0];
          const tpl = document.createElement("template");
          tpl.innerHTML = typeof root.message === "string" ? root.message : "";
          // A DocumentFragment has no attributes or innerHTML. Keep the wrapper in the inert template document.
          const body = tpl.content.ownerDocument.createElement("div");
          body.append(tpl.content);
          const attachments = [];
          if (Array.isArray(root.attachments)) {
            for (const att of root.attachments.slice(0, 20)) {
              if (att && typeof att.urls?.view === "string") {
                try {
                  const url = new URL(att.urls.view, origin);
                  if (url.origin !== origin || url.username || url.password || url.hash || url.href.length > 2048 ||
                      !url.pathname.startsWith("/pluginfile.php")) continue;
                  url.searchParams.delete("forcedownload");
                  attachments.push({label: redact(String(att.filename || "attachment").slice(0, 250)), source_url: redact(url.href)});
                } catch (_) { continue; }
              }
            }
          }
          for (const a of extractAttachments(body)) {
            if (!attachments.some(x => x.source_url === a.source_url)) attachments.push(a);
          }
          return {data: {
            discussion_id: discussionId,
            source: "ajax",
            subject: redact(String(root.subject || "").trim().slice(0, 300)),
            author: redact(String(root.author?.fullname || "").trim().slice(0, 150)),
            created_at: Number.isSafeInteger(root.timecreated) ? root.timecreated : null,
            modified_at: Number.isSafeInteger(root.timemodified) ? root.timemodified : null,
            body_html: cleanHtml(body, 40000),
            attachments,
          }};
        }
      }
    } catch (_) {}

    // 2. Fallback: fetch rendered discussion HTML inertly
    if (!stable()) return {error:"session_changed"};
    const fetched = await fetchHtml(`/mod/forum/discuss.php?d=${discussionId}`);
    if (fetched.error) return fetched;
    const {doc} = fetched;
    const post = doc.querySelector("article.forum-post-container, .forumpost.firstpost, .forumpost") || doc.querySelector("#region-main");
    if (!post) return {error:"invalid_response"};
    const subjectEl = post.querySelector("[data-region-content='forum-post-core-subject'], .subject, h3");
    const authorEl = post.querySelector("header a[href*='/user/view.php'], .author a, address a");
    const bodyEl = post.querySelector("[data-region-content='forum-post-core'], .post-content-container, .posting");
    const ts = parseTimestamp(post);
    return {data: {
      discussion_id: discussionId,
      source: "html",
      subject: redact((subjectEl?.textContent || "").trim().replace(/\s+/g, " ").slice(0, 300)),
      author: redact((authorEl?.textContent || "").trim().replace(/\s+/g, " ").slice(0, 150)),
      created_at: ts,
      modified_at: ts,
      body_html: cleanHtml(bodyEl, 40000),
      attachments: extractAttachments(post),
    }};
  }

  if (op === "assignment_detail") {
    if (!Number.isSafeInteger(assignmentId) || assignmentId <= 0) return {error:"invalid_arguments"};
    const fetched = await fetchHtml(`/mod/assign/view.php?id=${assignmentId}`);
    if (fetched.error) return fetched;
    const {doc} = fetched;
    const main = doc.querySelector("#region-main") || doc;
    const descEl = main.querySelector("#intro.activity-description, #activity-information .activity-description, .activity-description");
    const datesEl = main.querySelector("[data-region='activity-dates'], .activity-dates");
    const dateItems = [];
    if (datesEl) {
      for (const div of datesEl.querySelectorAll("div")) {
        const text = redact((div.textContent || "").trim().replace(/\s+/g, " "));
        if (text && !div.querySelector("div")) dateItems.push(text.slice(0, 200));
      }
      if (!dateItems.length) {
        const text = redact((datesEl.textContent || "").trim().replace(/\s+/g, " "));
        if (text) dateItems.push(text.slice(0, 300));
      }
    }
    const statusMap = {};
    for (const tr of main.querySelectorAll(".submissionstatustable tr, table.generaltable tr")) {
      const th = tr.querySelector("th");
      const td = tr.querySelector("td");
      if (!th || !td) continue;
      const k = redact((th.textContent || "").trim().replace(/\s+/g, " ").slice(0, 80));
      const v = redact((td.textContent || "").trim().replace(/\s+/g, " ").slice(0, 300));
      if (k && v && Object.keys(statusMap).length < 15) statusMap[k] = v;
    }
    const rubricEl = main.querySelector(".gradingform_rubric.preview, .gradingform_rubric");
    const rubricCriteria = [];
    if (rubricEl) {
      for (const crit of rubricEl.querySelectorAll("tr.criterion")) {
        const desc = redact((crit.querySelector(".description")?.textContent || "").trim().replace(/\s+/g, " ").slice(0, 400));
        const levels = [...crit.querySelectorAll(".level")].map(lv => ({
          definition: redact((lv.querySelector(".definition")?.textContent || "").trim().replace(/\s+/g, " ").slice(0, 400)),
          score_display: redact((lv.querySelector(".score, .scorevalue")?.textContent || "").trim().replace(/\s+/g, " ").slice(0, 80)),
        })).filter(x => x.definition || x.score_display);
        if (desc || levels.length) rubricCriteria.push({description: desc, levels});
      }
    }
    const attachRoot = main.querySelector(".activity-header, #intro, .box.py-3") || main;
    return {data: {
      assignment_id: assignmentId,
      dates: dateItems,
      status_rows: statusMap,
      description_html: cleanHtml(descEl, 40000),
      rubric_criteria: rubricCriteria.slice(0, 80),
      attachments: extractAttachments(attachRoot),
    }};
  }

  if (op === "quiz_detail") {
    if (!Number.isSafeInteger(quizId) || quizId <= 0) return {error:"invalid_arguments"};
    const fetched = await fetchHtml(`/mod/quiz/view.php?id=${quizId}`);
    if (fetched.error) return fetched;
    const {doc} = fetched;
    const main = doc.querySelector("#region-main") || doc;
    const descEl = main.querySelector("#intro.activity-description, .activity-description, .quizinfo");
    const datesEl = main.querySelector("[data-region='activity-dates'], .activity-dates");
    const dateItems = [];
    if (datesEl) {
      for (const div of datesEl.querySelectorAll("div")) {
        const text = redact((div.textContent || "").trim().replace(/\s+/g, " "));
        if (text && !div.querySelector("div")) dateItems.push(text.slice(0, 200));
      }
    }
    const infoLines = [...main.querySelectorAll(".quizinfo p")]
      .map(p => redact((p.textContent || "").trim().replace(/\s+/g, " ").slice(0, 250)))
      .filter(Boolean).slice(0, 15);
    return {data: {
      quiz_id: quizId,
      dates: dateItems,
      info: infoLines,
      description_html: cleanHtml(descEl, 24000),
    }};
  }

  return {error:"invalid_arguments"};
}

export async function fetchDeepGroup(page, request, origin, localSession, paceRequest, backend) {
  const jobs = request.batch ?? [request];
  if (!Array.isArray(jobs) || !jobs.length || jobs.length > 3 || (request.batch && backend !== "cdp"))
    return {error:"invalid_response"};

  // Keep one identity guard for the entire group, but execute jobs sequentially:
  // Moodle holds a per-session PHP lock on MoodleSession, so concurrent HTML fetches
  // in the same browser session contend and trigger fetch timeouts on eBwise.
  const items = [];
  for (const job of jobs) {
    if (items.length) await paceRequest();
    let result;
    try {
      result = await page.evaluate(runDeepFetch, {...job, origin, localSession});
    } catch (err) {
      return {error:"request_failed", transport:{stage:"deep_fetch_eval", op:job.op, reason:typeof err?.name === "string" ? err.name : "error"}};
    }
    if (result?.error || !result?.data) {
      const failure = {error:result?.error || "invalid_response"};
      if (result?.transport) failure.transport = result.transport;
      return failure;
    }
    items.push(result.data);
  }
  return {data:request.batch ? {items} : items[0]};
}
