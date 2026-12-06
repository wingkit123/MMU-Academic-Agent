export async function readRenderedContent({origin, localSession, courses, assignments, announcementId,
  assignmentId = null, announcementTitleObserved = false, coursePage = null,
  attachmentPdf = false, attachmentProbe = false, attachmentProbeBytes = false, attachmentText = false, assignmentCourseId = null}) {
  if (location.origin !== origin) return {error:"origin_mismatch"};
  const key = globalThis.M?.cfg?.sesskey;
  const pageURL = new URL(location.href);
  const stable = () => location.href === pageURL.href && globalThis[Symbol.for(localSession)]?.();
  if (typeof key !== "string" || !key || document.body.classList.contains("notloggedin")) return {error:"login_required"};
  if (!stable()) return {error:"session_changed"};

  function numericParam(url, name) {
    const values = url.searchParams.getAll(name);
    return values.length === 1 ? positiveId(values[0]) : null;
  }
  const positiveId = (value) => /^[1-9][0-9]{0,9}$/.test(value) && Number(value) <= 2147483647 ? Number(value) : null;
  const redacted = (text) => text.split(key).join("[redacted]")
    .replace(/([?&](?:sesskey|token|wstoken|password)=)[^&#\s"']+/gi, "$1[redacted]");
  const hidden = '[hidden], [aria-hidden="true" i], .d-none, .hidden';
  const excluded = `script, style, template, iframe, form, input, textarea, select, button, [contenteditable], ${hidden}`;
  function isExcluded(element) {
    if (element.closest(excluded)) return true;
    for (let node = element; node; node = node.parentElement) {
      const style = node.isConnected ? getComputedStyle(node) : node.style;
      if (style?.display === "none" || style?.visibility === "hidden" || style?.visibility === "collapse" ||
          style?.contentVisibility === "hidden" || style?.opacity === "0") return true;
    }
    return false;
  }

  function fragment(element, limit, rubric = false) {
    if (!element) return {status:"not_observed"};
    if (!element.textContent.trim()) return {status:"empty"};
    if (isExcluded(element)) return {status:"not_observed"};
    if (element.outerHTML.length > limit) return {status:"over_limit"};
    const copy = element.cloneNode(true);
    // Style checks use the source tree. A detached clone loses the page stylesheet context.
    const copyNodes = [...copy.querySelectorAll("*")];
    [...element.querySelectorAll("*")].forEach((node, index) => {
      if (isExcluded(node)) copyNodes[index].remove();
    });
    const walker = document.createTreeWalker(copy, NodeFilter.SHOW_COMMENT);
    const comments = [];
    while (walker.nextNode()) comments.push(walker.currentNode);
    for (const comment of comments) comment.remove();
    const classes = ["criteria", "criterion", "description", "levels", "level", "definition", "scorevalue"];
    for (const node of [copy, ...copy.querySelectorAll("*")]) {
      const kept = rubric ? classes.filter(name => node.classList.contains(name)) : [];
      const start = node.tagName === "OL" ? node.getAttribute("start") : null;
      for (const attr of [...node.attributes]) node.removeAttribute(attr.name);
      if (/^[1-9][0-9]{0,3}$/.test(start)) node.setAttribute("start", start);
      if (kept.length) node.setAttribute("class", kept.join(" "));
    }
    return copy.textContent.trim() ? {status:"observed", html:redacted(copy.outerHTML)} : {status:"empty"};
  }

  function assignmentFiles(region) {
    if (!region) return {status:"not_observed", links:[]};
    const contextId = String(globalThis.M?.cfg?.contextid);
    if (!/^[1-9][0-9]{0,9}$/.test(contextId) || globalThis.M?.cfg?.contextInstanceId !== pageId) {
      return {status:"context_not_verified", links:[]};
    }
    if (region.outerHTML.length > 32000) return {status:"over_limit", links:[]};
    const links = new Map();
    for (const anchor of region.querySelectorAll("a[href]")) {
      if (isExcluded(anchor)) continue;
      let url;
      try { url = new URL(anchor.getAttribute("href"), origin); } catch (_) { continue; }
      if (url.origin !== origin || url.username || url.password || url.hash ||
          url.href.length > 2048 || url.href.includes(key)) continue;
      const queryPath = url.pathname === "/pluginfile.php";
      const files = url.searchParams.getAll("file");
      if ([...url.searchParams].some(([name, value]) =>
        !(name === "forcedownload" && value === "1") && !(queryPath && name === "file"))) continue;
      const path = queryPath ? files[0] : url.pathname.slice("/pluginfile.php".length);
      if (queryPath && (files.length !== 1 || path.includes(key) || /[\\\x00-\x1f]|%(?:25|2e|2f|5c)/i.test(path) ||
          path.split("/").slice(1).some(part => !part || part === "." || part === ".."))) continue;
      if (!queryPath && !url.pathname.startsWith("/pluginfile.php/")) continue;
      const match = /^\/([1-9][0-9]*)\/mod_assign\/(intro\/|(?:introattachment|activityattachment)\/0\/).+/.exec(path);
      if (match?.[1] !== contextId) continue;
      url.searchParams.delete("forcedownload");
      if (links.size === 20 && !links.has(url.href)) return {status:"over_limit", links:[]};
      links.set(url.href, {source_url:url.href, label:redacted((anchor.innerText ?? anchor.textContent).trim().slice(0, 250))});
    }
    return {status:links.size ? "observed" : "not_observed", links:[...links.values()]};
  }

  const pageId = numericParam(pageURL, "id");
  const params = [...pageURL.searchParams.keys()];
  if (coursePage !== null) {
    if (pageURL.pathname !== "/mod/page/view.php" || document.body.id !== "page-mod-page-view" ||
        params.length !== 1 || params[0] !== "id" || pageId !== coursePage.id) {
      return {data:{status:"target_course_page_not_open"}};
    }
    const cfg = globalThis.M.cfg;
    if (cfg.courseId !== coursePage.courseId || !courses.includes(cfg.courseId) || cfg.contextInstanceId !== pageId) {
      return {data:{status:"course_page_context_not_verified"}};
    }
    const regions = [...document.querySelectorAll("#region-main .generalbox.center.clearfix")]
      .filter(node => !isExcluded(node));
    const body = regions.length > 1 ? {status:"ambiguous"} : fragment(regions[0], 64000);
    return {data:{status:"course_page", id:pageId, body}};
  }
  const instructionPage = params.length === 2 && params.includes("id") &&
    pageURL.searchParams.getAll("action").length === 1 && pageURL.searchParams.get("action") === "editsubmission";
  const assignmentPage = pageURL.pathname === "/mod/assign/view.php" &&
    document.body.id === "page-mod-assign-view" && (instructionPage || (params.length === 1 && params[0] === "id"));
  if (assignmentId !== null && (!assignmentPage || pageId !== assignmentId)) {
    return {data:{status:"target_assignment_page_not_open"}};
  }
  if (assignmentPage && announcementId === null) {
    if (!assignments.includes(pageId)) return {data:{status:"assignment_not_in_snapshot"}};
    if (assignmentCourseId !== null && (!courses.includes(assignmentCourseId) || globalThis.M.cfg.courseId !== assignmentCourseId)) {
      return {data:{status:"assignment_context_not_verified"}};
    }
    const descriptionSelector = instructionPage ? '[data-for="page-activity-header"] #intro.activity-description' :
      "#activity-information .activity-description, #intro.activity-description";
    const descriptions = [...document.querySelectorAll(descriptionSelector)]
      .filter(node => !isExcluded(node));
    const rubrics = instructionPage ? [] : [...document.querySelectorAll("#region-main .gradingform_rubric.preview")]
      .filter(node => !isExcluded(node));
    if (attachmentPdf || attachmentProbe || attachmentText) {
      if (assignmentId !== pageId || !courses.includes(assignmentCourseId) ||
          globalThis.M.cfg.courseId !== assignmentCourseId) return {data:{status:"assignment_context_not_verified"}};
      const files = descriptions.length === 1 ? assignmentFiles(descriptions[0]) : {status:"ambiguous", links:[]};
      if (files.status !== "observed") return {data:{status:"attachment_not_observed"}};
      const pdfs = files.links.filter(({source_url}) => {
        const url = new URL(source_url);
        const path = url.pathname === "/pluginfile.php" ? url.searchParams.get("file") : url.pathname;
        try { return decodeURIComponent(path).toLowerCase().endsWith(".pdf"); } catch (_) { return false; }
      });
      if (attachmentText) {
        const other = files.links.filter(file => !pdfs.includes(file));
        if (other.length !== 1) return {data:{status:other.length ? "ambiguous_attachment" : "other_attachment_not_observed"}};
        try {
          const url = other[0].source_url;
          const response = await fetch(url, {credentials:"same-origin", cache:"no-store", redirect:"error", signal:AbortSignal.timeout(10000)});
          if (!stable()) return {error:"session_changed"};
          if (response.status === 401 || response.status === 403) return {error:"login_required"};
          if (!response.ok || response.url !== url) return {data:{status:"attachment_request_failed"}};
          if (/^(?:text\/html|application\/xhtml\+xml)(?:;|$)/i.test(response.headers.get("content-type") || "")) {
            await response.body?.cancel();
            return {data:{status:"attachment_type_rejected"}};
          }
          const reader = response.body?.getReader();
          if (!reader) return {data:{status:"attachment_request_failed"}};
          const decoder = new TextDecoder("utf-8", {fatal:true});
          let size = 0, text = "";
          while (true) {
            const {done, value} = await reader.read();
            if (done) break;
            size += value.length;
            if (size > 2097152) { await reader.cancel(); return {data:{status:"attachment_over_limit"}}; }
            text += decoder.decode(value, {stream:true});
          }
          text += decoder.decode();
          if (!stable()) return {error:"session_changed"};
          const controls = [...text].filter(c => /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(c)).length;
          if (!text || controls / text.length >= 0.01 || /^\s*(?:<!doctype\s+html|<html\b)/i.test(text)) return {data:{status:"attachment_type_rejected"}};
          return {data:{status:"attachment_text", id:pageId, source_url:url, size, text}};
        } catch (_) { return {data:{status:"attachment_request_failed"}}; }
      }
      if (attachmentProbe) {
        const other = files.links.filter(file => !pdfs.includes(file));
        if (other.length !== 1) return {data:{status:other.length ? "ambiguous_attachment" : "other_attachment_not_observed"}};
        try {
          const url = other[0].source_url;
          const response = await fetch(url, {method:attachmentProbeBytes ? "GET" : "HEAD", credentials:"same-origin", cache:"no-store",
            ...(attachmentProbeBytes ? {headers:{Range:"bytes=0-4095"}} : {}), redirect:"error", signal:AbortSignal.timeout(10000)});
          if (!stable()) return {error:"session_changed"};
          if (response.status === 401 || response.status === 403) return {error:"login_required"};
          if (!response.ok || response.url !== url) return {data:{status:"attachment_request_failed"}};
          if (attachmentProbeBytes) {
            const range = /^bytes 0-([0-9]+)\/([0-9]+)$/i.exec(response.headers.get("content-range") || "");
            if (response.status !== 206 || !range || Number(range[1]) > 4095 || Number(range[1]) >= Number(range[2])) {
              await response.body?.cancel();
              return {data:{status:"attachment_range_unavailable"}};
            }
            const reader = response.body?.getReader();
            if (!reader) return {data:{status:"attachment_request_failed"}};
            const {value, done} = await reader.read();
            await reader.cancel();
            if (!stable()) return {error:"session_changed"};
            const bytes = done ? new Uint8Array() : value.subarray(0, 4096);
            const head = String.fromCharCode(...bytes.subarray(0, 12));
            let textLike = false;
            try {
              const sample = new TextDecoder("utf-8", {fatal:true}).decode(bytes, {stream:true});
              const controls = [...sample].filter(c => /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(c)).length;
              textLike = sample.length > 0 && controls / sample.length < 0.01;
            } catch (_) {}
            const kind = head.startsWith("%PDF-") ? "pdf" : head.startsWith("PK\x03\x04") ? "zip_container" :
              bytes.length >= 8 && [0xd0,0xcf,0x11,0xe0,0xa1,0xb1,0x1a,0xe1].every((n,i) => bytes[i] === n) ? "ole_container" :
              head.startsWith("{\\rtf") ? "rtf" : head.startsWith("GIF8") ||
              (bytes[0] === 0x89 && head.slice(1,4) === "PNG") || (bytes[0] === 0xff && bytes[1] === 0xd8) ? "image" :
              head.trimStart().startsWith("<!DOCTYPE") || head.trimStart().startsWith("<html") ? "html" : textLike ? "text_like" : "other";
            return {data:{status:"attachment_signature", type_group:kind}};
          }
          const mime = (response.headers.get("content-type") || "").split(";", 1)[0].trim().toLowerCase();
          const group = mime === "application/pdf" ? "pdf" :
            /^(application\/(msword|vnd\.openxmlformats-officedocument\..+|vnd\.ms-.+))$/.test(mime) ? "office" :
            /^image\//.test(mime) ? "image" : /^text\//.test(mime) ? "text" :
            /^(audio|video)\//.test(mime) ? "media" :
            /^(application\/(zip|x-zip-compressed|x-rar-compressed|x-7z-compressed|gzip))$/.test(mime) ? "archive" :
            mime === "application/octet-stream" ? "binary" :
            mime === "" ? "missing" : mime.startsWith("application/") ? "application_other" : "other";
          return {data:{status:"attachment_metadata", type_group:group}};
        } catch (_) { return {data:{status:"attachment_request_failed"}}; }
      }
      if (pdfs.length !== 1) return {data:{status:pdfs.length ? "ambiguous_pdf" : "pdf_not_observed"}};
      try {
        const url = pdfs[0].source_url;
        const response = await fetch(url, {credentials:"same-origin", cache:"no-store", redirect:"error", signal:AbortSignal.timeout(10000)});
        if (!stable()) return {error:"session_changed"};
        if (response.status === 401 || response.status === 403) return {error:"login_required"};
        if (!response.ok || response.url !== url) return {data:{status:"attachment_request_failed"}};
        if (!/^(application\/pdf|application\/octet-stream)(?:;|$)/i.test(response.headers.get("content-type") || "")) return {data:{status:"attachment_type_rejected"}};
        const reader = response.body?.getReader();
        if (!reader) return {data:{status:"attachment_request_failed"}};
        let size = 0, chunks = [];
        while (true) {
          const {done, value} = await reader.read();
          if (done) break;
          size += value.length;
          if (size > 2097152) { await reader.cancel(); return {data:{status:"attachment_over_limit"}}; }
          chunks.push(value);
        }
        if (!stable()) return {error:"session_changed"};
        const bytes = new Uint8Array(size); let offset = 0;
        for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
        if (size < 5 || String.fromCharCode(...bytes.slice(0, 5)) !== "%PDF-") return {data:{status:"attachment_type_rejected"}};
        let binary = "";
        for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
        return {data:{status:"attachment_pdf", id:pageId, source_url:url, size, base64:btoa(binary)}};
      } catch (_) { return {data:{status:"attachment_request_failed"}}; }
    }
    const select = (nodes, limit, rubric) => nodes.length > 1
      ? {status:"ambiguous"} : fragment(nodes[0], limit, rubric);
    return {data:{status:"assignment_page", id:pageId,
      instruction_page:instructionPage,
      attachments:descriptions.length > 1 ? {status:"ambiguous", links:[]} : assignmentFiles(descriptions[0]),
      description:select(descriptions, 32000, false), rubric:select(rubrics, 64000, true)}};
  }
  if (pageURL.pathname === "/mod/forum/discuss.php" && document.body.id === "page-mod-forum-discuss") {
    const id = numericParam(pageURL, "d");
    if (!id || params.length !== 1 || params[0] !== "d" || id !== announcementId) {
      return {data:{status:"exact_announcement_page_required"}};
    }
    if (!announcementTitleObserved || !courses.includes(globalThis.M.cfg.courseId)) {
      return {data:{status:"announcement_listing_evidence_required"}};
    }
    const roots = [...document.querySelectorAll(
      '#region-main [data-content="forum-discussion"] article[data-region="post"] > .firstpost.starter[data-content="forum-post"]',
    )].filter(node => !isExcluded(node));
    if (roots.length !== 1) return {data:{status:"announcement_root_not_verified"}};
    const root = roots[0];
    const postId = positiveId(root.dataset.postId);
    if (!postId || root.parentElement.id !== `p${postId}`) return {data:{status:"announcement_root_not_verified"}};
    const subjects = root.querySelectorAll(':scope > [data-region-content="forum-post-core"] > header [data-region-content="forum-post-core-subject"]');
    const bodies = root.querySelectorAll(`:scope > [data-region-content="forum-post-core"] > .body-content-container > .content-alignment-container > #post-content-${postId}`);
    const title = subjects.length === 1 && !isExcluded(subjects[0]) && (subjects[0].innerText ?? subjects[0].textContent).trim();
    if (!title || bodies.length !== 1) return {data:{status:"announcement_root_not_verified"}};
    return {data:{status:"announcement_body", list_source:"rendered_discussion", item:{id, title:redacted(title.slice(0, 500))},
      body:fragment(bodies[0], 32000), source_created_at:null, source_modified_at:null}};
  }
  const links = new Map();
  const ambiguous = new Set();
  function observeLink(anchor, expectedId = null, useFullTitle = false) {
    let url;
    try { url = new URL(anchor.getAttribute("href"), origin); } catch (_) { return; }
    const id = numericParam(url, "d");
    if (isExcluded(anchor) || (expectedId !== null && expectedId !== id)) return;
    const visibleTitle = (anchor.innerText ?? anchor.textContent).trim();
    const title = useFullTitle ? (anchor.getAttribute("title")?.trim() || visibleTitle) : visibleTitle;
    if (url.origin === origin && !url.username && !url.password && !url.hash &&
        url.pathname === "/mod/forum/discuss.php" && [...url.searchParams.keys()].every(k => k === "d") &&
        id !== null && visibleTitle) {
      const safeTitle = redacted(title.slice(0, 500));
      if (links.has(id) && links.get(id).title !== safeTitle) ambiguous.add(id);
      links.set(id, {id, title:safeTitle});
    }
  }
  let courseId = pageId, forumId, itemLimitReached;
  let listSource = "recent_news_block";
  if (pageURL.pathname === "/mod/forum/view.php" && document.body.id === "page-mod-forum-view" &&
      document.body.classList.contains("forumtype-news")) {
    listSource = "news_forum_page";
    const cfg = globalThis.M.cfg;
    courseId = cfg.courseId;
    const forumParam = numericParam(pageURL, "f");
    if (!courses.includes(courseId) || !positiveId(cfg.contextInstanceId) || !positiveId(cfg.contextid) ||
        (params.includes("id") ? pageId !== cfg.contextInstanceId || params.includes("f") : forumParam === null)) {
      return {data:{status:"news_forum_not_verified"}};
    }
    const lists = [...document.querySelectorAll('#region-main div[id^="discussion-list-"][data-gradable-itemtype="forum"]')]
      .filter(node => !isExcluded(node) && Number(node.dataset.cmid) === cfg.contextInstanceId &&
        Number(node.dataset.contextid) === cfg.contextid);
    if (lists.length !== 1) return {data:{status:"news_forum_list_not_verified"}};
    const rows = lists[0].querySelectorAll('table.discussion-list > tbody > tr[data-region="discussion-list-item"]');
    itemLimitReached = rows.length > 50;
    forumId = forumParam;
    for (const row of [...rows].slice(0, 50)) {
      if (isExcluded(row)) continue;
      const id = positiveId(row.dataset.discussionid), rowForum = positiveId(row.dataset.forumid);
      if (rowForum === null || (forumId !== null && rowForum !== forumId)) {
        return {data:{status:"news_forum_not_verified"}};
      }
      forumId = rowForum;
      const subjects = row.querySelectorAll("th.topic a[href]");
      if (id !== null && subjects.length === 1) observeLink(subjects[0], id, true);
    }
  } else {
    if (pageURL.pathname !== "/course/view.php" || !courses.includes(pageId)) {
      return {data:{status:"no_supported_page"}};
    }
    const blocks = [...document.querySelectorAll('section.block_news_items[data-block="news_items"]')]
      .filter(node => !isExcluded(node));
    if (blocks.length !== 1) return {data:{status:blocks.length ? "ambiguous_news_block" : "news_block_not_observed"}};
    const anchors = blocks[0].querySelectorAll("li.post .info > a[href]");
    itemLimitReached = anchors.length > 50;
    for (const anchor of [...anchors].slice(0, 50)) observeLink(anchor);
    if (announcementId !== null) {
      const forumIds = [...blocks[0].querySelectorAll(".footer a[href]")].flatMap(anchor => {
        if (isExcluded(anchor)) return [];
        try {
          const url = new URL(anchor.getAttribute("href"), origin);
          const id = numericParam(url, "f");
          return url.origin === origin && !url.username && !url.password && !url.hash &&
            url.pathname === "/mod/forum/view.php" && [...url.searchParams.keys()].every(k => k === "f") &&
            id !== null ? [id] : [];
        } catch (_) { return []; }
      });
      if (forumIds.length === 1) forumId = forumIds[0];
    }
  }
  for (const id of ambiguous) links.delete(id);
  if (announcementId === null) {
    return {data:{status:listSource, items:[...links.values()], item_limit_reached:itemLimitReached}};
  }
  const selectedId = announcementId === "first_visible" ? links.keys().next().value : announcementId;
  if (ambiguous.has(selectedId)) return {data:{status:"announcement_ambiguous"}};
  const item = links.get(selectedId);
  if (!item) return {data:{status:"announcement_not_observed"}};
  if (!forumId) return {data:{status:"news_forum_not_verified"}};
  const method = "mod_forum_get_discussion_posts";
  const endpoint = new URL("/lib/ajax/service.php", origin);
  endpoint.searchParams.set("sesskey", key);
  endpoint.searchParams.set("info", method);
  if (!stable()) return {error:"session_changed"};
  try {
    const response = await fetch(endpoint, {
      method:"POST", credentials:"same-origin", redirect:"error",
      headers:{"Content-Type":"application/json"}, signal:AbortSignal.timeout(10000),
      body:JSON.stringify([{index:0, methodname:method, args:{discussionid:selectedId,
        sortby:"created", sortdirection:"ASC", includeinlineattachments:false}}]),
    });
    if (!stable()) return {error:"session_changed"};
    if (response.status === 401) return {error:"login_required"};
    if (!response.ok) return {data:{status:"announcement_http_error", http_status:response.status}};
    const reader = response.body?.getReader();
    if (!reader) return {data:{status:"announcement_invalid_envelope", http_status:response.status}};
    const decoder = new TextDecoder();
    let bytes = 0, json = "";
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > 500000) {
        await reader.cancel().catch(() => {});
        return {data:{status:"announcement_response_over_limit", http_status:response.status}};
      }
      json += decoder.decode(value, {stream:true});
    }
    let envelope;
    try { envelope = JSON.parse(json + decoder.decode()); } catch (_) {
      return {data:{status:"announcement_invalid_envelope", http_status:response.status}};
    }
    if (!stable()) return {error:"session_changed"};
    if (!Array.isArray(envelope) || envelope.length !== 1 || typeof envelope[0]?.error !== "boolean") {
      return {data:{status:"announcement_invalid_envelope", http_status:response.status}};
    }
    if (envelope[0].error) {
      const code = String(envelope[0].exception?.errorcode || "").toLowerCase();
      if (["invalidsesskey", "requireloginerror", "notloggedin", "invalidsession", "servicerequireslogin"].includes(code)) {
        return {error:"login_required"};
      }
      const allowed = ["accessexception", "nopermissions", "servicenotavailable", "invalidparameter"];
      return {data:{status:["accessexception", "nopermissions"].includes(code)
        ? "announcement_access_denied" : "announcement_service_error", http_status:response.status,
        moodle_code:allowed.includes(code) ? code : "other"}};
    }
    const data = envelope[0].data;
    if (data?.courseid !== courseId || data.forumid !== forumId || !Array.isArray(data.posts) || data.posts.length > 250) {
      return {data:{status:"announcement_invalid_response", http_status:response.status}};
    }
    const roots = data.posts.filter(post => post?.discussionid === selectedId && post.hasparent === false &&
      (post.parentid === null || post.parentid === 0));
    const post = roots[0];
    if (roots.length !== 1 || post.capabilities?.view !== true || post.isdeleted !== false || post.isprivatereply !== false) {
      return {data:{status:"announcement_body_not_observed", http_status:response.status}};
    }
    if (typeof post.message !== "string" || post.message.length > 32000) {
      return {data:{status:"announcement_body_invalid_or_over_limit", http_status:response.status}};
    }
    const template = document.createElement("template");
    const section = template.content.appendChild(document.createElement("section"));
    section.innerHTML = post.message;
    const timestamp = (value) => Number.isSafeInteger(value) && value > 0 ? value : null;
    return {data:{status:"announcement_body", http_status:response.status, item, list_source:listSource,
      body:fragment(section, 32000), source_created_at:timestamp(post.timecreated),
      source_modified_at:timestamp(post.timemodified)}};
  } catch (_) {
    return {error:"request_failed"};
  }
}
