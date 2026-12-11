const allowed = new Set(["core_course_get_enrolled_courses_by_timeline_classification", "core_calendar_get_action_events_by_timesort", "core_courseformat_get_state"]);
function output(obj) { console.log("MMU_RESULT:" + JSON.stringify(obj)); }
function liveCreator(entry) {
  return entry.createdBy === "agent" || (entry.createdBy === "user" && entry.name === INPUT.space &&
    entry.id === INPUT.approvedUserSpace?.id && entry.profileId === INPUT.approvedUserSpace.profileId);
}
let claimedUserSpace = false;
let cdpSession = null;
try {
  if (!allowed.has(INPUT.function) && !(INPUT.health && INPUT.function === "core_webservice_get_site_info")) throw new Error("not_allowed");
  let expectedUserId = null;
  if (INPUT.mode !== "synthetic" && !INPUT.enrollmentNonce) {
    const {spawnSync} = await import("node:child_process");
    const {readAccountPin} = await import(INPUT.pinTransportUri);
    expectedUserId = readAccountPin(spawnSync, INPUT.pythonPath);
  }
  let task, page, liveProfileId;
  if (INPUT.browserBackend === "cdp") {
    const {acquireCdpPage} = await import(INPUT.cdpAdapterUri);
    cdpSession = await acquireCdpPage({
      cdpUrl: INPUT.cdpUrl,
      origin: INPUT.origin,
      allowBlank: INPUT.mode === "synthetic",
      notFoundError: "login_required",
    });
    page = cdpSession.page;
  } else if (INPUT.mode === "user_space") {
    const entries = (await ego.listTaskSpaces()).taskSpaces.filter(s => s.id === 2);
    if (entries.length !== 1 || entries[0].createdBy !== "user" || entries[0].profileId !== INPUT.profileId) throw new Error("space_mismatch");
    if (entries[0].ownership !== "user") throw new Error("user_control");
    task = await claimTaskSpace(2);
    claimedUserSpace = true;
    const actual = (await ego.listTaskSpaces()).taskSpaces.find(s => s.id === 2);
    if (!actual || actual.profileId !== INPUT.profileId || task.ownership !== "agent") throw new Error("space_mismatch");
    const matches = (await task.tabs()).filter(t => { try { return new URL(t.url).origin === INPUT.origin; } catch (_) { return false; } });
    if (matches.length !== 1) throw new Error(matches.length ? "ambiguous_page" : "login_required");
    page = matches[0].label ? task.page(matches[0].label) : await task.adopt(matches[0].page);
  } else {
    let profileId = INPUT.profileId;
    if (INPUT.mode === "synthetic") {
      const matches = (await profiles()).filter(p => p.name === "MMU Academic" && p.id === INPUT.profileId);
      if (matches.length !== 1) throw new Error("profile_not_unique");
      profileId = matches[0].id;
    }
    const spaces = (await ego.listTaskSpaces()).taskSpaces;
    if (INPUT.mode === "shared_session") {
      const selected = spaces.filter(s => s.id === 2);
      const targetId = spaces.filter(s => s.id === INPUT.spaceId);
      if (selected.length !== 1 || selected[0].createdBy !== "user" || selected[0].profileId !== profileId || !Number.isSafeInteger(INPUT.spaceId) || INPUT.spaceId <= 0 || INPUT.spaceId === 2 || targetId.length !== 1) throw new Error("space_mismatch");
    }
    const existing = spaces.filter(s => s.name === INPUT.space);
    if (INPUT.mode === "live" && existing.length === 1) {
      const match = existing[0];
      if (match.ownership !== "agent") throw new Error("user_control");
      if (INPUT.enrollmentNonce) profileId = match.profileId;
      if (!Number.isSafeInteger(match.id) || match.id <= 0 || !profileId ||
          spaces.filter(s => s.id === match.id).length !== 1 ||
          (INPUT.spaceId != null && INPUT.spaceId !== match.id) ||
          (await profiles()).filter(p => p.id === profileId).length !== 1) throw new Error("space_mismatch");
      liveProfileId = profileId;
    }
    if (existing.length > 1 || (existing.length === 1 && (existing[0].profileId !== profileId || (INPUT.mode === "live" && !liveCreator(existing[0])) || (INPUT.mode === "shared_session" && (existing[0].createdBy !== "agent" || existing[0].id !== INPUT.spaceId))))) throw new Error("space_mismatch");
    if (!existing.length && INPUT.mode !== "synthetic") throw new Error("session_not_prepared");
    if (existing.length && existing[0].ownership !== "agent") throw new Error("user_control");
    task = existing.length ? await taskSpace(existing[0].id) : await taskSpace(INPUT.space, {profileId});
    const actualMatches = (await ego.listTaskSpaces()).taskSpaces.filter(s => s.id === task.spaceId);
    const actual = actualMatches[0];
    if (actualMatches.length !== 1 || actual.profileId !== profileId || (INPUT.mode === "live" && (actual.id !== existing[0].id || actual.name !== INPUT.space || actual.createdBy !== existing[0].createdBy)) || (INPUT.mode === "shared_session" && (actual.createdBy !== "agent" || actual.id !== INPUT.spaceId))) throw new Error("space_mismatch");
    if (task.ownership !== "agent" || actual.ownership !== "agent") throw new Error("user_control");
    const pages = await task.pages();
    if (INPUT.mode === "synthetic" && pages.length === 1) {
      const current = await pages[0].url();
      if (current === "about:blank" || current === "chrome://new-tab-page/") await pages[0].goto(INPUT.origin + "/");
    }
    const candidates = [];
    for (const candidate of pages) {
      const current = await candidate.url();
      try { const url = new URL(current); if (url.origin === INPUT.origin && url.protocol === new URL(INPUT.origin).protocol && !url.username && !url.password) candidates.push(candidate); } catch (_) {}
    }
    if (candidates.length !== 1) throw new Error(candidates.length ? "ambiguous_page" : "login_required");
    page = candidates[0];
  }
  const selectedTargetId = cdpSession ? null : page.targetId;
  async function verifySharedControl() {
    if (cdpSession) {
      await cdpSession.verifyControl();
      return;
    }
    if (INPUT.mode === "live") {
      const spaces = (await ego.listTaskSpaces()).taskSpaces;
      const ids = spaces.filter(s => s.id === task.spaceId), names = spaces.filter(s => s.name === INPUT.space);
      if (ids.length !== 1 || names.length !== 1 || ids[0] !== names[0] || ids[0].profileId !== liveProfileId || !liveCreator(ids[0])) throw new Error("space_mismatch");
      if (ids[0].ownership !== "agent" || task.ownership !== "agent") throw new Error("user_control");
      const tabs = await task.tabs();
      if (!Array.isArray(tabs)) throw new Error("space_mismatch");
      const matches = tabs.filter(t => { const u = new URL(t.url); return u.origin === INPUT.origin && u.protocol === new URL(INPUT.origin).protocol && !u.username && !u.password; });
      if (matches.length !== 1 || !matches[0].label || matches[0].label !== page.label || typeof selectedTargetId !== "string" || !selectedTargetId || page.targetId !== selectedTargetId || matches[0].targetId !== selectedTargetId) throw new Error("space_mismatch");
      const final = (await ego.listTaskSpaces()).taskSpaces;
      const finalIds = final.filter(s => s.id === task.spaceId), finalNames = final.filter(s => s.name === INPUT.space);
      if (finalIds.length !== 1 || finalNames.length !== 1 || finalIds[0] !== finalNames[0] || finalIds[0].profileId !== ids[0].profileId || finalIds[0].createdBy !== ids[0].createdBy) throw new Error("space_mismatch");
      if (finalIds[0].ownership !== "agent") throw new Error("user_control");
      return;
    }
    if (INPUT.mode !== "shared_session") return;
    const spaces = (await ego.listTaskSpaces()).taskSpaces;
    const source = spaces.filter(s => s.id === 2), entries = spaces.filter(s => s.id === INPUT.spaceId), names = spaces.filter(s => s.name === INPUT.space);
    if (source.length !== 1 || source[0].createdBy !== "user" || source[0].profileId !== INPUT.profileId || entries.length !== 1 || names.length !== 1 || entries[0] !== names[0] || entries[0].profileId !== INPUT.profileId || entries[0].createdBy !== "agent") throw new Error("space_mismatch");
    if (entries[0].ownership !== "agent") throw new Error("user_control");
    const tabs = await task.tabs();
    if (!Array.isArray(tabs)) throw new Error("space_mismatch");
    const matches = tabs.filter(t => { const u = new URL(t.url); return u.origin === INPUT.origin && u.protocol === new URL(INPUT.origin).protocol && !u.username && !u.password; });
    if (matches.length !== 1 || !matches[0].label || matches[0].label !== page.label || typeof selectedTargetId !== "string" || !selectedTargetId || page.targetId !== selectedTargetId || matches[0].targetId !== selectedTargetId) throw new Error("space_mismatch");
    const final = (await ego.listTaskSpaces()).taskSpaces;
    const finalSource = final.filter(s => s.id === 2), finalIds = final.filter(s => s.id === INPUT.spaceId), finalNames = final.filter(s => s.name === INPUT.space);
    if (finalSource.length !== 1 || finalSource[0].createdBy !== "user" || finalSource[0].profileId !== INPUT.profileId || finalIds.length !== 1 || finalNames.length !== 1 || finalIds[0] !== finalNames[0] || finalIds[0].profileId !== INPUT.profileId || finalIds[0].createdBy !== "agent") throw new Error("space_mismatch");
    if (finalIds[0].ownership !== "agent") throw new Error("user_control");
  }
  const synthetic = INPUT.mode === "synthetic";
  const localSession = synthetic ? null : (await import("node:crypto")).randomUUID();
  let lastRequestAt = 0;
  async function paceRequest() {
    const remaining = 250 - (performance.now() - lastRequestAt);
    if (lastRequestAt && remaining > 0) await new Promise(resolve => setTimeout(resolve, remaining));
    await verifySharedControl();
    lastRequestAt = performance.now();
  }
  async function checkIdentity(phase) {
    await paceRequest();
    const identity = await page.evaluate(async ({origin, expectedUserId, localSession, phase, nonce}) => {
      if (location.origin !== origin || location.protocol !== "https:") return {error:"origin_mismatch"};
      const key = globalThis.M?.cfg?.sesskey;
      if (typeof key !== "string" || !key || document.body?.classList?.contains("notloggedin")) return {error:"login_required"};
      const slot = Symbol.for(localSession);
      if (phase === "after" && !globalThis[slot]?.()) return {error:"session_changed", reason:"identity_guard_missing"};
      const stable = () => location.origin === origin && location.protocol === "https:" && globalThis.M?.cfg?.sesskey === key;
      const endpoint = origin + "/user/profile.php";
      let response;
      try {
        response = await fetch(endpoint, {credentials:"same-origin", cache:"no-store", redirect:"manual", signal:AbortSignal.timeout(7000)});
        if (response.type === "opaqueredirect" || [401, 403].includes(response.status)) return {error:"login_required", http_status:response.status || undefined};
        if (!response.ok || response.url !== endpoint || !/^text\/html(?:;|$)/i.test(response.headers.get("content-type") || "")) return {error:"account_unverified", http_status:response.status};
        const html = await response.text();
        if (html.length > 2000000) return {error:"account_unverified"};
        if (!stable()) return {error:"session_changed", reason:"page_session_changed"};
        // Template contents stay inert. Do not load assets or run scripts from the profile.
        const template = document.createElement("template");
        template.innerHTML = html;
        const trees = template.content.querySelectorAll(".profile_tree");
        if (trees.length !== 1) return {error:"account_unverified"};
        function localURL(link) {
          try {
            const url = new URL(link.getAttribute("href"), endpoint);
            return url.protocol === "https:" && url.origin === origin && !url.username && !url.password && !url.hash ? url : null;
          } catch (_) { return null; }
        }
        // Standard Moodle logout in the user menu carries the current session key.
        const logout = [...template.content.querySelectorAll(".usermenu a[href], #user-action-menu a[href]")]
          .map(localURL).filter(url => url?.pathname === "/login/logout.php");
        if (!logout.length) return {error:"login_required"};
        if (!logout.every(url => {
          const keys = url.searchParams.getAll("sesskey");
          return keys.length === 1 && keys[0] === key;
        })) return {error:"session_changed", reason:"profile_session_mismatch"};
        // Identity proof from the user's OWN profile page. Two link kinds are accepted:
        //  - Forum activity links: /mod/forum/user.php?id=<uid>[&mode=discussions]
        //  - Course profile links: /user/view.php?id=<uid>&course=<cid> (the "Course details"
        //    list of active courses, the same place users are told to read their ID from).
        // Every ID found must be the same single value; anything inconsistent fails closed.
        const ids = {posts:[], discussions:[], course:[]};
        const validId = value => /^[1-9][0-9]{0,15}$/.test(value) && Number.isSafeInteger(Number(value));
        for (const anchor of trees[0].querySelectorAll("a[href]")) {
          const url = localURL(anchor);
          if (url?.pathname === "/user/view.php") {
            const values = url.searchParams.getAll("id"), courses = url.searchParams.getAll("course");
            if (values.length !== 1 || courses.length !== 1 || !validId(values[0]) || !validId(courses[0]) ||
                [...url.searchParams.keys()].some(name => !["id", "course", "showallcourses"].includes(name))) return {error:"account_unverified", reason:"profile_link_invalid"};
            ids.course.push(values[0]);
            continue;
          }
          if (url?.pathname !== "/mod/forum/user.php") continue;
          const modes = url.searchParams.getAll("mode"), values = url.searchParams.getAll("id");
          const mode = modes.length === 0 ? "posts" : modes[0];
          if (modes.length > 1 || !["posts", "discussions"].includes(mode) || values.length !== 1 ||
              [...url.searchParams.keys()].some(name => name !== "id" && name !== "mode") ||
              !validId(values[0])) return {error:"account_unverified", reason:"profile_link_invalid"};
          ids[mode].push(values[0]);
        }
        if (ids.posts.length > 1 || ids.discussions.length > 1) return {error:"account_unverified", reason:"profile_link_duplicate"};
        const forumIds = [...ids.posts, ...ids.discussions];
        if (forumIds.length === 1) return {error:"account_unverified", reason:"profile_link_incomplete"};
        const distinct = new Set([...forumIds, ...ids.course]);
        if (distinct.size === 0) return {error:"account_unverified", reason:"profile_identity_missing"};
        if (distinct.size !== 1) return {error:"account_unverified", reason:"profile_identity_inconsistent"};
        const profileId = [...distinct][0];
        if (expectedUserId !== null && Number(profileId) !== expectedUserId) return {error:"account_mismatch"};
        if (nonce) {
          const encoder = new TextEncoder();
          const proof = await crypto.subtle.digest("SHA-256", encoder.encode(nonce + ":" + profileId));
          return stable() ? {proof:Array.from(new Uint8Array(proof), n => n.toString(16).padStart(2, "0")).join("")} : {error:"session_changed", reason:"page_session_changed"};
        }
        if (phase === "before") {
          globalThis[slot] = stable;
          setTimeout(() => { delete globalThis[slot]; }, 30000);
        }
        return stable() ? {verified:true} : {error:"session_changed", reason:"page_session_changed"};
      } catch (_) { return {error:"request_failed", http_status:response?.status}; }
      finally { if (phase === "after") delete globalThis[slot]; }
    }, {origin:INPUT.origin, expectedUserId, localSession, phase, nonce:INPUT.enrollmentNonce});
    await verifySharedControl();
    return identity;
  }
  async function requireIdentity(phase) {
    const identity = await checkIdentity(phase);
    if (identity.error || (phase !== "enroll" && identity.verified !== true)) {
      throw Object.assign(new Error(identity.error || "account_unverified"), {
        transport:{stage:`account_${phase}`, http_status:identity.http_status, reason:identity.reason},
      });
    }
    return identity;
  }
  if (INPUT.enrollmentNonce) {
    const result = await requireIdentity("enroll");
    const binding = cdpSession
      ? {backend:"cdp", cdpUrl:cdpSession.cdpUrl, origin:INPUT.origin}
      : {id:task.spaceId, profileId:liveProfileId, name:INPUT.space};
    output({data:{proof:result.proof, binding}});
  } else {
    await verifySharedControl();
    if (!synthetic) {
      await requireIdentity("before");
      await paceRequest();
    }
    const response = INPUT.rendered
      ? await page.evaluate((await import(INPUT.renderedReaderUri)).readRenderedContent, {
        origin:INPUT.origin, localSession, courses:INPUT.rendered.courses,
        assignments:INPUT.rendered.assignments, announcementId:INPUT.rendered.announcementId,
        assignmentId:INPUT.rendered.assignmentId,
        announcementTitleObserved:INPUT.rendered.announcementTitleObserved,
        coursePage:INPUT.rendered.coursePage,
        attachmentPdf:INPUT.rendered.attachmentPdf === true,
        attachmentProbe:INPUT.rendered.attachmentProbe === true,
        attachmentProbeBytes:INPUT.rendered.attachmentProbeBytes === true,
        attachmentText:INPUT.rendered.attachmentText === true,
        assignmentCourseId:INPUT.rendered.assignmentCourseId ?? null,
      })
      : INPUT.deepFetch
      ? await page.evaluate((await import(INPUT.deepFetchUri)).runDeepFetch, {
        origin:INPUT.origin, localSession, ...INPUT.deepFetch,
      })
      : await page.evaluate(async ({origin, method, params, summaryOnly, assignmentId, folderId, forumMetadata, deepCatalog, allowRetry, localSession}) => {
      if (location.origin !== origin || location.protocol !== new URL(origin).protocol) return {error:"origin_mismatch"};
      if (globalThis.document?.body?.classList?.contains("notloggedin")) return {error:"login_required"};
      const key = globalThis.M?.cfg?.sesskey;
      if (typeof key !== "string" || !key) return {error:"login_required"};
      const sessionStable = () => globalThis.M?.cfg?.sesskey === key && location.origin === origin && location.protocol === new URL(origin).protocol && (!localSession || globalThis[Symbol.for(localSession)]?.());
      if (!sessionStable()) return {error:"session_changed"};
      if (method === "core_webservice_get_site_info") return sessionStable() ? {data:{session_hint:true}} : {error:"session_changed"};
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 10000);
      let res;
      try {
        const endpoint = new URL("/lib/ajax/service.php", origin);
        endpoint.searchParams.set("sesskey", key);
        endpoint.searchParams.set("info", method);
        const options = {method:"POST", credentials:"same-origin", redirect:"error", signal:controller.signal, headers:{"Content-Type":"application/json"}, body:JSON.stringify([{index:0, methodname:method, args:params}])};
        res = await fetch(endpoint, options);
        if (!sessionStable()) return {error:"session_changed"};
        if (res.status === 503 && allowRetry) {
          await new Promise(resolve => setTimeout(resolve, 1000));
          if (!sessionStable()) return {error:"session_changed"};
          res = await fetch(endpoint, options);
          if (!sessionStable()) return {error:"session_changed"};
        }
        const failure = (error) => ({error, transport:{stage:"moodle_ajax", http_status:res.status}});
        if (res.status === 401 || res.status === 403) return failure("login_required");
        if (res.status === 429) return failure("rate_limited");
        if (!res.ok) return failure("moodle_error");
        const body = await res.json();
        if (!sessionStable()) return {error:"session_changed"};
        if (!Array.isArray(body) || body.length !== 1 || !body[0] || typeof body[0] !== "object" || typeof body[0].error !== "boolean") return failure("invalid_response");
        if (body[0].error) {
          const code = String(body[0].exception?.errorcode || "").toLowerCase();
          return failure(["invalidsesskey", "requireloginerror", "notloggedin", "invalidsession", "servicerequireslogin"].includes(code) ? "login_required" : "moodle_error");
        }
        if (method === "core_courseformat_get_state" && (typeof body[0].data !== "string" || body[0].data.length > 2000000)) return {error:"invalid_response"};
        if (summaryOnly && method !== "core_courseformat_get_state") {
          const field = method === "core_course_get_enrolled_courses_by_timeline_classification" ? "courses" : "events";
          const items = body[0].data?.[field];
          if (!Array.isArray(items)) return {error:"invalid_response"};
          return {data:{item_count:items.length}};
        }
        const encodedKey = encodeURIComponent(key);
        const variants = [...new Set([key, encodedKey, encodedKey.replace(/%[0-9A-F]{2}/g, x => x.toLowerCase())])];
        function containsSecret(value) { return variants.some(secret => value.includes(secret)); }
        function sanitize(x) {
          if (Array.isArray(x)) return x.map(sanitize);
          if (x && typeof x === "object") return Object.fromEntries(Object.entries(x).filter(([k])=>!/(sesskey|token|password|cookie|privatekey)/i.test(k) && !containsSecret(k)).map(([k,v])=>[k,sanitize(v)]));
          if (typeof x === "string") {
            for (const secret of variants) x = x.split(secret).join("[redacted]");
            return x.replace(/([?&](?:sesskey|token|wstoken|password)=)[^&#\s"']+/gi,"$1[redacted]");
          }
          return x;
        }
        if (method === "core_courseformat_get_state") {
          let state;
          try { state = JSON.parse(body[0].data); } catch (_) { return {error:"invalid_response"}; }
          if (![params.courseid, String(params.courseid)].includes(state?.course?.id) || !Array.isArray(state.cm) || state.cm.length > 10000) return {error:"invalid_response"};
          if (deepCatalog) {
            const forums = [], assignments = [], quizzes = [], seen = new Set();
            for (const cm of state.cm) {
              if (!cm || typeof cm !== "object" || typeof cm.visible !== "boolean" || typeof cm.uservisible !== "boolean") return {error:"invalid_response"};
              if (!cm.visible || !cm.uservisible) continue;
              if (!["forum", "assign", "quiz", "workshop"].includes(cm.module)) continue;
              const id = typeof cm.id === "string" && /^[1-9][0-9]*$/.test(cm.id) ? Number(cm.id) : cm.id;
              if (!Number.isSafeInteger(id) || id <= 0 || (typeof cm.id === "string" && String(id) !== cm.id) || seen.has(id) || typeof cm.name !== "string" || !cm.name.trim() || cm.name.length > 500) return {error:"invalid_response"};
              seen.add(id);
              const item = {id, name:sanitize(cm.name), module:cm.module, sectionnumber:Number.isSafeInteger(cm.sectionnumber) ? cm.sectionnumber : 0};
              if (cm.module === "forum") forums.push(item);
              else if (cm.module === "assign" || cm.module === "workshop") assignments.push(item);
              else if (cm.module === "quiz") quizzes.push(item);
            }
            return {data:{forums, assignments, quizzes, complete:false, coverage:"visible_active_course_catalog"}};
          }
          if (forumMetadata) {
            const forums = [], seen = new Set();
            for (const cm of state.cm) {
              if (!cm || typeof cm !== "object" || typeof cm.visible !== "boolean" || typeof cm.uservisible !== "boolean") return {error:"invalid_response"};
              if (!cm.visible || !cm.uservisible || cm.module !== "forum") continue;
              const id = typeof cm.id === "string" && /^[1-9][0-9]*$/.test(cm.id) ? Number(cm.id) : cm.id;
              if (!Number.isSafeInteger(id) || id <= 0 || (typeof cm.id === "string" && String(id) !== cm.id) || seen.has(id) || typeof cm.name !== "string" || !cm.name.trim() || cm.name.length > 500) return {error:"invalid_response"};
              seen.add(id);
              forums.push({id, name:sanitize(cm.name)});
            }
            return {data:{forums, complete:false, coverage:"visible_forum_metadata_only"}};
          }
          const result = {assignments:[], materials:[], coverage:"visible_course_module_metadata_only", complete:false};
          const types = new Set(["resource", "folder", "url", "page", "book", "imscp"]), seen = new Set();
          for (const cm of state.cm) {
            if (!cm || typeof cm !== "object" || typeof cm.visible !== "boolean" || typeof cm.uservisible !== "boolean") return {error:"invalid_response"};
            if (!cm.visible || !cm.uservisible) continue;
            if (typeof cm.module !== "string") return {error:"invalid_response"};
            if (cm.module !== "assign" && !types.has(cm.module)) continue;
            const id = typeof cm.id === "string" && /^[1-9][0-9]*$/.test(cm.id) ? Number(cm.id) : cm.id;
            if (!Number.isSafeInteger(id) || id <= 0 || (typeof cm.id === "string" && String(id) !== cm.id) || seen.has(id) || typeof cm.name !== "string" || cm.name.length > 4096 || !Number.isSafeInteger(cm.sectionnumber) || cm.sectionnumber < 0) return {error:"invalid_response"};
            seen.add(id);
            result[cm.module === "assign" ? "assignments" : "materials"].push({id, name:sanitize(cm.name), module:cm.module, sectionnumber:cm.sectionnumber});
          }
          if (summaryOnly) {
            const path = location.pathname;
            const rendered = path === "/mod/assign/view.php" ? "assignment" :
              path === "/mod/forum/view.php" || path === "/mod/forum/discuss.php" ? "forum" : "other";
            const assignment = assignmentId === null ? result.assignments[0] :
              result.assignments.find(item => item.id === assignmentId);
            const id = folderId === null ? assignment?.id :
              result.materials.find(item => item.id === folderId && item.module === "folder")?.id;
            return {data:{rendered, visible_assignments:result.assignments.length, id}};
          }
          return {data:result};
        }
        const data = sanitize(body[0].data);
        return sessionStable() ? {data} : {error:"session_changed"};
      } catch (_) { return {error:"request_failed", transport:{stage:"moodle_ajax", http_status:res?.status}}; }
      finally { clearTimeout(timeout); }
    }, {origin:INPUT.origin, method:INPUT.function, params:INPUT.params, summaryOnly:INPUT.summaryOnly === true,
      assignmentId:INPUT.assignmentId ?? null, folderId:INPUT.folderId ?? null, forumMetadata:INPUT.forumMetadata === true, deepCatalog:INPUT.deepCatalog === true, allowRetry:synthetic, localSession});
    await verifySharedControl();
    if (!synthetic && !response.error) {
      await requireIdentity("after");
    }
    if (INPUT.summaryOnly && INPUT.function === "core_courseformat_get_state" && !response.error) {
      const {id, ...receipt} = response.data;
      if (id === undefined) {
        const status = INPUT.folderId !== undefined ? "folder_not_observed" :
          INPUT.assignmentId === undefined ? "no_visible_assignment" : "assignment_not_observed";
        output({data:{...receipt, status}});
      } else {
        await requireIdentity("before");
        await paceRequest();
        const result = await page.evaluate(async ({id, receipt, origin, localSession, folder}) => {
          const key = globalThis.M?.cfg?.sesskey;
          const sessionStable = () => location.origin === origin && globalThis[Symbol.for(localSession)]?.();
          function isExcluded(element) {
            if (element.closest('script, style, template, iframe, form, [hidden], [aria-hidden="true" i], .d-none, .hidden')) return true;
            for (let node = element; node; node = node.parentElement) {
              const style = node.isConnected ? getComputedStyle(node) : node.style;
              if (style?.display === "none" || style?.visibility === "hidden" || style?.visibility === "collapse" ||
                  style?.contentVisibility === "hidden" || style?.opacity === "0") return true;
            }
            return false;
          }
          function folderLinks(root, transport, observedStatus, missingStatus) {
            const trees = [...root.querySelectorAll(".foldertree")].filter(node => !isExcluded(node));
            if (trees.length !== 1) return {data:{...transport, status:trees.length ? "folder_tree_ambiguous" : missingStatus}};
            const links = new Map();
            const anchors = trees[0].querySelectorAll("a[href]");
            for (const anchor of [...anchors].slice(0, 100)) {
              if (isExcluded(anchor)) continue;
              try {
                const url = new URL(anchor.getAttribute("href"), origin);
                if (url.origin === origin && !url.username && !url.password && !url.hash && !url.href.includes(key) &&
                    /^\/pluginfile\.php\/[1-9][0-9]*\/mod_folder\/content\/[0-9]+\/.+/.test(url.pathname) &&
                    [...url.searchParams].every(([name, value]) => name === "forcedownload" && value === "1") &&
                    url.href.length <= 2048) {
                  url.search = "";
                  const name = (anchor.innerText ?? anchor.textContent).trim().slice(0, 250).split(key).join("[redacted]");
                  links.set(url.href, {source_url:url.href, label:name});
                }
              } catch (_) {}
            }
            return {data:{...transport, status:observedStatus, file_count:links.size,
              item_limit_reached:anchors.length > 100, file_links:[...links.values()], module_id:id}};
          }
          const endpoint = new URL("/lib/ajax/service.php", origin);
          endpoint.searchParams.set("sesskey", key);
          try {
            if (!sessionStable()) return {error:"session_changed"};
            const here = new URL(location.href);
            if (folder && here.pathname === "/mod/folder/view.php" &&
                here.searchParams.getAll("id").length === 1 && here.searchParams.get("id") === String(id) &&
                [...here.searchParams.keys()].every(name => name === "id") && document.body.id === "page-mod-folder-view") {
              const main = document.querySelector("#region-main");
              if (!main) return {data:{...receipt, status:"rendered_folder_not_observed"}};
              return folderLinks(main, receipt, "rendered_folder_observed", "rendered_folder_not_observed");
            }
            const cardMethod = "core_course_get_module";
            endpoint.searchParams.set("info", cardMethod);
            const card = await fetch(endpoint, {method:"POST", credentials:"same-origin", redirect:"error",
              signal:AbortSignal.timeout(10000), headers:{"Content-Type":"application/json"},
              body:JSON.stringify([{index:0, methodname:cardMethod, args:{id}}])});
            if (!sessionStable()) return {error:"session_changed"};
            if (card.status === 401) return {error:"login_required"};
            const transport = {...receipt, http_status:card.status};
            if (card.status === 403) return {data:{...transport, status:"access_denied"}};
            if (!card.ok) return {data:{...transport, status:"http_error"}};
            const reader = card.body?.getReader();
            if (!reader) return {data:{...transport, status:"invalid_envelope"}};
            const decoder = new TextDecoder();
            let bytes = 0, json = "";
            for (;;) {
              const {done, value} = await reader.read();
              if (done) break;
              bytes += value.byteLength;
              // Allow JSON escaping of the 500,000-character fragment plus envelope overhead.
              if (bytes > 3_100_000) {
                await reader.cancel().catch(() => {});
                return {data:{...transport, status:"response_over_limit"}};
              }
              json += decoder.decode(value, {stream:true});
            }
            if (!sessionStable()) return {error:"session_changed"};
            let envelope;
            try { envelope = JSON.parse(json + decoder.decode()); }
            catch (_) { return {data:{...transport, status:"invalid_envelope"}}; }
            if (!Array.isArray(envelope) || envelope.length !== 1 || typeof envelope[0]?.error !== "boolean") {
              return {data:{...transport, status:"invalid_envelope"}};
            }
            if (envelope[0].error) {
              const code = String(envelope[0].exception?.errorcode || "").toLowerCase();
              if (["invalidsesskey", "requireloginerror", "notloggedin", "invalidsession", "servicerequireslogin"].includes(code)) {
                return {error:"login_required"};
              }
              const allowedCodes = ["accessexception", "nopermissions", "servicenotavailable", "invalidparameter"];
              return {data:{...transport,
                status:["accessexception", "nopermissions"].includes(code) ? "access_denied" : "moodle_error",
                moodle_code:allowedCodes.includes(code) ? code : "other",
              }};
            }
            const html = envelope[0].data;
            if (typeof html !== "string" || !html || html.length > 500000) {
              return {data:{...transport, status:"invalid_fragment"}};
            }
            const template = document.createElement("template");
            template.innerHTML = html;
            const roots = template.content.querySelectorAll(`[data-for="cmitem"][data-id="${id}"], [id="module-${id}"]`);
            if (roots.length !== 1) return {data:{...transport, status:"module_unverified"}};
            const root = roots[0];
            if (folder) return folderLinks(root, transport, "inline_folder_observed", "inline_folder_not_observed");
            const descriptionSelector = ".activity-altcontent, .activity-description";
            const descriptions = [...root.querySelectorAll(descriptionSelector)].filter(node =>
              !isExcluded(node) && !node.parentElement?.closest(descriptionSelector));
            const region = descriptions.length === 1 ? descriptions[0].cloneNode(true) : null;
            const fileLinks = new Map();
            let fileLimitReached = false;
            if (region) {
              for (const node of region.querySelectorAll("*")) if (isExcluded(node)) node.remove();
              for (const anchor of region.querySelectorAll("a[href]")) {
                try {
                  const url = new URL(anchor.getAttribute("href"), origin);
                  if (url.origin === origin && !url.username && !url.password && !url.hash &&
                      /^\/pluginfile\.php\/[1-9][0-9]*\/mod_assign\/intro(?:attachment)?\//.test(url.pathname) &&
                      [...url.searchParams].every(([name, value]) => name === "forcedownload" && value === "1") &&
                      url.href.length <= 2048 && !url.href.includes(key)) {
                    url.search = "";
                    if (fileLinks.size >= 20 && !fileLinks.has(url.href)) {
                      fileLimitReached = true;
                      break;
                    }
                    fileLinks.set(url.href, anchor.textContent.trim().slice(0, 250).split(key).join("[redacted]"));
                  }
                } catch (_) {}
              }
              for (const node of [region, ...region.querySelectorAll("*")]) {
                const start = node.tagName === "OL" ? node.getAttribute("start") : null;
                for (const attr of [...node.attributes]) node.removeAttribute(attr.name);
                if (/^[1-9][0-9]{0,3}$/.test(start)) node.setAttribute("start", start);
              }
            }
            const fragment = region?.outerHTML;
            const descriptionPresent = !!region?.textContent.trim();
            const descriptionStatus = descriptions.length > 1 ? "ambiguous" : !descriptionPresent ? "not_observed" :
              fragment.length > 16000 ? "over_limit" : "observed";
            return {data:{...transport, status:"verified_course_card",
              description_present:descriptionPresent,
              description_status:descriptionStatus,
              rubric_markup_present:!!root.querySelector(".gradingform_rubric"),
              attachment_links_observed:fileLinks.size,
              attachment_link_limit_reached:fileLimitReached,
              module_id:id,
              file_links:[...fileLinks].map(([source_url, label]) => ({source_url, label})),
              ...(fragment && fragment.length <= 16000 ? {
                fragment:fragment.split(key).join("[redacted]"),
              } : {}),
            }};
          } catch (_) { return {error:"request_failed"}; }
        }, {id, receipt, origin:INPUT.origin, localSession, folder:INPUT.folderId !== undefined});
        await verifySharedControl();
        if (!result.error) {
          await requireIdentity("after");
        }
        output(result);
      }
    } else {
      output(INPUT.mode === "user_space" ? {...response, claimedUserSpace} : response);
    }
  }
} catch (e) {
  const safe = new Set(["not_allowed", "account_unavailable", "account_unverified", "account_mismatch", "session_changed", "origin_mismatch", "moodle_error", "invalid_response", "request_failed", "rate_limited", "profile_not_unique", "space_mismatch", "login_required", "session_not_prepared", "user_control", "ambiguous_page", "cdp_unavailable", "invalid_cdp_url", "browser_dependency_missing"]);
  const fallback = (cdpSession || INPUT.browserBackend === "cdp") ? "cdp_unavailable" : "ego_unavailable";
  const failure = {error:e?.error_code === "EGO_TASK_SPACE_USER_IN_CONTROL" ? "user_control" : safe.has(e.message) ? e.message : fallback};
  if (e?.transport) failure.transport = e.transport;
  output(INPUT.mode === "user_space" ? {...failure, claimedUserSpace} : failure);
} finally {
  if (cdpSession) await cdpSession.close();
}
