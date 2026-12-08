function out(result) { console.log("MMU_METADATA:" + JSON.stringify(result)); }
let cdpSession = null;
try {
  let enrolledUserId = null;
  if (INPUT.mode !== "synthetic") {
    const {spawnSync} = await import("node:child_process");
    const {readAccountPin} = await import(INPUT.pinTransportUri);
    enrolledUserId = readAccountPin(spawnSync, INPUT.pythonPath);
  }
  if (INPUT.mode !== "shared_session") {
    if (INPUT.browserBackend !== "cdp") {
      const p = (await profiles()).filter(x => x.name === "MMU Academic" && x.id === INPUT.profileId);
      if (p.length !== 1) throw Error("profile_mismatch");
    }
  }
  let pinnedId = null, task = null, selectedPage = null, selectedTargetId = null;
  async function verify() {
    if (cdpSession) {
      await cdpSession.verifyControl();
      return null;
    }
    const spaces = (await ego.listTaskSpaces()).taskSpaces, entries = spaces.filter(s => s.name === INPUT.space);
    if (entries.length !== 1 || entries[0].profileId !== INPUT.profileId) throw Error("space_unavailable");
    if (!Number.isSafeInteger(entries[0].id) || entries[0].id < 1 || (pinnedId !== null && entries[0].id !== pinnedId)) throw Error("space_unavailable");
    pinnedId = entries[0].id;
    const ids = spaces.filter(s => s.id === pinnedId);
    if (ids.length !== 1 || ids[0] !== entries[0]) throw Error("space_unavailable");
    if (INPUT.mode === "shared_session") {
      const source = spaces.filter(s => s.id === 2);
      if (source.length !== 1 || source[0].createdBy !== "user" || source[0].profileId !== INPUT.profileId || pinnedId !== INPUT.spaceId || entries[0].createdBy !== "agent") throw Error("space_unavailable");
    }
    if (entries[0].ownership !== "agent") throw Error("user_control");
    if (INPUT.mode !== "synthetic" && task && selectedPage) {
      const tabs = await task.tabs();
      if (!Array.isArray(tabs)) throw Error("space_unavailable");
      const matches = tabs.filter(t => { const u = new URL(t.url); return u.origin === INPUT.origin && u.protocol === new URL(INPUT.origin).protocol && !u.username && !u.password; });
      if (matches.length !== 1 || !matches[0].label || matches[0].label !== selectedPage.label || typeof selectedTargetId !== "string" || !selectedTargetId || selectedPage.targetId !== selectedTargetId || matches[0].targetId !== selectedTargetId) throw Error("space_unavailable");
      const final = (await ego.listTaskSpaces()).taskSpaces;
      const finalIds = final.filter(s => s.id === pinnedId), finalNames = final.filter(s => s.name === INPUT.space);
      if (finalIds.length !== 1 || finalNames.length !== 1 || finalIds[0] !== finalNames[0] || finalIds[0].profileId !== INPUT.profileId) throw Error("space_unavailable");
      if (INPUT.mode === "shared_session") {
        const source = final.filter(s => s.id === 2);
        if (source.length !== 1 || source[0].createdBy !== "user" || source[0].profileId !== INPUT.profileId || finalIds[0].id !== INPUT.spaceId || finalIds[0].createdBy !== "agent") throw Error("space_unavailable");
      }
      if (finalIds[0].ownership !== "agent") throw Error("user_control");
    }
    return entries[0];
  }
  let page;
  if (INPUT.browserBackend === "cdp") {
    const {acquireCdpPage} = await import(INPUT.cdpAdapterUri);
    cdpSession = await acquireCdpPage({
      cdpUrl: INPUT.cdpUrl,
      origin: INPUT.origin,
      allowBlank: INPUT.mode === "synthetic",
      notFoundError: "page_unavailable",
    });
    if (!Number.isInteger(INPUT.maxCourses) || INPUT.maxCourses < 1 || INPUT.maxCourses > 5) throw Error("invalid_arguments");
    page = cdpSession.page;
    selectedPage = page;
  } else {
    const entry = await verify(); task = await taskSpace(entry.id);
    if (task.spaceId !== entry.id) throw Error("space_unavailable");
    if (task.ownership !== "agent") throw Error("user_control");
    const candidates = [];
    for (const candidate of await task.pages()) { const u = new URL(await candidate.url()); if (u.origin === INPUT.origin && u.protocol === new URL(INPUT.origin).protocol && !u.username && !u.password) candidates.push(candidate); }
    if (candidates.length !== 1) throw Error("page_unavailable");
    if (!Number.isInteger(INPUT.maxCourses) || INPUT.maxCourses < 1 || INPUT.maxCourses > 5) throw Error("invalid_arguments");
    page = candidates[0]; selectedPage = page; selectedTargetId = page.targetId;
  }
  let runUserId = enrolledUserId;
  async function read(kind, courseId) {
    await verify();
    const result = await page.evaluate(async ({origin, kind, courseId, maxCourses, expectedUserId}) => {
      if (location.origin !== origin || location.protocol !== new URL(origin).protocol) return {error:"origin_mismatch"};
      if (globalThis.document?.body?.classList?.contains("notloggedin")) return {error:"login_required"};
      const key = globalThis.M?.cfg?.sesskey;
      if (typeof key !== "string" || !key) return {error:"login_required"};
      const userId = globalThis.M?.cfg?.userId;
      if (!Number.isSafeInteger(userId) || userId <= 0) return {error:"account_unverified"};
      if (expectedUserId !== null && userId !== expectedUserId) return {error:"session_changed"};
      const sessionStable = () => globalThis.M?.cfg?.userId === userId && globalThis.M?.cfg?.sesskey === key && location.origin === origin && location.protocol === new URL(origin).protocol;
      const method = kind === "courses" ? "core_course_get_enrolled_courses_by_timeline_classification" : "core_courseformat_get_state";
      const args = kind === "courses" ? {classification:"inprogress",limit:maxCourses,offset:0} : {courseid:courseId};
      const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 10000);
      try {
        const url = new URL("/lib/ajax/service.php",origin); url.searchParams.set("sesskey",key); url.searchParams.set("info",method);
        const response = await fetch(url,{method:"POST",credentials:"same-origin",redirect:"error",signal:controller.signal,headers:{"Content-Type":"application/json"},body:JSON.stringify([{index:0,methodname:method,args}])});
        if (!sessionStable()) return {error:"session_changed"};
        if (response.status === 401 || response.status === 403) return {error:"login_required"};
        if (!response.ok) return {error:"request_failed"};
        const body = await response.json();
        if (!sessionStable()) return {error:"session_changed"};
        if (!Array.isArray(body) || body.length !== 1 || !body[0] || typeof body[0] !== "object" || typeof body[0].error !== "boolean") return {error:"invalid_response"};
        if (body[0].error) {
          const code = String(body[0].exception?.errorcode || "").toLowerCase();
          return {error:["invalidsesskey","requireloginerror","notloggedin","invalidsession","servicerequireslogin"].includes(code) ? "login_required" : "moodle_error"};
        }
        if (kind === "courses") {
          const courses = body[0].data?.courses;
          if (!Array.isArray(courses) || courses.length > maxCourses) return {error:"course_schema"};
          const ids = courses.map(c=>c?.id);
          if (ids.some(id=>!Number.isSafeInteger(id)||id<1) || new Set(ids).size !== ids.length) return {error:"course_id_schema"};
          return expectedUserId === null ? {ids,userId} : {ids};
        }
        const raw = body[0].data;
        if (typeof raw !== "string" || raw.length > 2000000) return {error:"state_type_schema"};
        const state = JSON.parse(raw);
        if (state?.course?.id !== courseId && state?.course?.id !== String(courseId)) return {error:"state_identity_schema"};
        if (!Array.isArray(state.cm) || state.cm.length > 10000) return {error:"state_modules_schema"};
        const materials = new Set(["resource","folder","url","page","book","imscp"]); let assignments = 0, resources = 0;
        for (const item of state.cm) {
          if (!item || typeof item !== "object" || typeof item.visible !== "boolean" || typeof item.uservisible !== "boolean" || typeof item.module !== "string") return {error:"module_schema"};
          if (item.visible && item.uservisible) { if (item.module === "assign") assignments++; if (materials.has(item.module)) resources++; }
        }
        return expectedUserId === null ? {assignments,resources,userId} : {assignments,resources};
      } catch (_) { return {error:"request_failed"}; }
      finally { clearTimeout(timer); }
    }, {origin:INPUT.origin,kind,courseId,maxCourses:INPUT.maxCourses,expectedUserId:runUserId});
    await verify();
    if (!result || typeof result !== "object" || Array.isArray(result)) return {error:"invalid_response"};
    const errors = new Set(["origin_mismatch","login_required","account_unverified","session_changed","request_failed","invalid_response","moodle_error","course_schema","course_id_schema","state_type_schema","state_identity_schema","state_modules_schema","module_schema"]);
    if ("error" in result) return {error:errors.has(result.error) ? result.error : "invalid_response"};
    if (runUserId === null) {
      if (!Number.isSafeInteger(result.userId) || result.userId <= 0) return {error:"invalid_response"};
      runUserId = result.userId;
    }
    if (kind === "courses") {
      if (!Array.isArray(result.ids) || result.ids.length > INPUT.maxCourses || result.ids.some(id=>!Number.isSafeInteger(id)||id<1) || new Set(result.ids).size !== result.ids.length) return {error:"invalid_response"};
      return {ids:result.ids};
    }
    if (!Number.isSafeInteger(result.assignments) || !Number.isSafeInteger(result.resources) || result.assignments < 0 || result.resources < 0 || result.assignments + result.resources > 10000) return {error:"invalid_response"};
    return {assignments:result.assignments,resources:result.resources};
  }
  const courses = await read("courses",0);
  if (courses.error) out(courses);
  else if (!courses.ids.length) out({status:"no_active_courses"});
  else {
    let assignments = 0, resources = 0, error = null;
    for (const id of courses.ids) {
      await new Promise(resolve => setTimeout(resolve,250));
      const result = await read("state",id);
      if (result.error) { error = result.error; break; }
      assignments += result.assignments; resources += result.resources;
    }
    out(error ? {error} : {status:"ok",courses_sampled:courses.ids.length,assignments,resources,coverage:"visible_module_metadata_only"});
  }
} catch (e) {
  const allowed = new Set(["account_unavailable","profile_mismatch","space_unavailable","user_control","page_unavailable","invalid_arguments","ambiguous_page","session_changed","cdp_unavailable","invalid_cdp_url","browser_dependency_missing"]);
  const fallback = (cdpSession || INPUT.browserBackend === "cdp") ? "cdp_unavailable" : "ego_unavailable";
  out({error:e?.error_code === "EGO_TASK_SPACE_USER_IN_CONTROL" ? "user_control" : allowed.has(e.message) ? e.message : fallback});
} finally {
  if (cdpSession) await cdpSession.close();
}
