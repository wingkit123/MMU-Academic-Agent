function out(result) { console.log("MMU_METADATA:" + JSON.stringify(result)); }
let cdpSession = null;
try {
  let targetPage;
  async function verify() {
    if (cdpSession) {
      await cdpSession.verifyControl();
      return null;
    }
    const spaces = (await ego.listTaskSpaces()).taskSpaces;
    const entries = spaces.filter(s => s.name === INPUT.space);
    if (entries.length !== 1 || entries[0].profileId !== INPUT.profileId) throw new Error("space_unavailable");
    if (INPUT.mode === "shared_session") {
      const source = spaces.filter(s => s.id === 2), ids = spaces.filter(s => s.id === INPUT.spaceId);
      if (source.length !== 1 || source[0].createdBy !== "user" || source[0].profileId !== INPUT.profileId || ids.length !== 1 || ids[0] !== entries[0] || entries[0].createdBy !== "agent") throw new Error("space_unavailable");
    }
    if (entries[0].ownership !== "agent") throw new Error("user_control");
    return entries[0];
  }
  if (INPUT.browserBackend === "cdp") {
    const {acquireCdpPage} = await import(INPUT.cdpAdapterUri);
    cdpSession = await acquireCdpPage({
      cdpUrl: INPUT.cdpUrl,
      origin: INPUT.origin,
      allowBlank: INPUT.mode === "synthetic",
      notFoundError: "page_unavailable",
    });
    targetPage = cdpSession.page;
  } else {
    if (INPUT.mode !== "shared_session") {
      const profilesMatched = (await profiles()).filter(p => p.name === "MMU Academic" && p.id === INPUT.profileId);
      if (profilesMatched.length !== 1) throw new Error("profile_mismatch");
    }
    const entries = [await verify()];
    const task = await taskSpace(entries[0].id);
    if (task.spaceId !== entries[0].id || task.ownership !== "agent") throw new Error("space_unavailable");
    const candidates = [];
    for (const page of await task.pages()) {
      if (new URL(await page.url()).origin === INPUT.origin) candidates.push(page);
    }
    if (candidates.length !== 1) throw new Error("page_unavailable");
    targetPage = candidates[0];
  }
  await verify();
  const summary = await targetPage.evaluate(async ({origin, maxCourses}) => {
    if (location.origin !== origin) return {error:"origin_mismatch"};
    if (globalThis.document?.body?.classList?.contains("notloggedin")) return {error:"login_required"};
    const key = globalThis.M?.cfg?.sesskey;
    if (typeof key !== "string" || !key) return {error:"login_required"};
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 25000);
    async function call(method, args) {
      const url = new URL("/lib/ajax/service.php", origin);
      url.searchParams.set("sesskey", key); url.searchParams.set("info", method);
      const response = await fetch(url, {method:"POST", credentials:"same-origin", redirect:"error", signal:controller.signal, headers:{"Content-Type":"application/json"}, body:JSON.stringify([{index:0,methodname:method,args}])});
      if (response.status === 401 || response.status === 403) return {error:"login_required"};
      if (!response.ok) return {error:"request_failed"};
      const body = await response.json();
      if (!Array.isArray(body) || body.length !== 1 || !body[0] || typeof body[0] !== "object") return {error:"invalid_response"};
      if (body[0].error) return {error:"moodle_error"};
      return {data:body[0].data};
    }
    try {
      if (!Number.isInteger(maxCourses) || maxCourses < 1 || maxCourses > 5) return {error:"invalid_arguments"};
      const list = await call("core_course_get_enrolled_courses_by_timeline_classification", {classification:"inprogress", limit:maxCourses, offset:0});
      if (list.error) return list;
      if (!Array.isArray(list.data?.courses) || list.data.courses.length > maxCourses) return {error:"course_schema"};
      if (!list.data.courses.length) return {status:"no_active_courses"};
      const materials = new Set(["resource","folder","url","page","book","imscp"]);
      let assignments = 0, resources = 0;
      const seen = new Set();
      for (const course of list.data.courses) {
        const id = course?.id;
        if (!Number.isSafeInteger(id) || id < 1 || seen.has(id)) return {error:"course_id_schema"};
        seen.add(id);
        await new Promise(resolve => setTimeout(resolve, 250));
        const response = await call("core_courseformat_get_state", {courseid:id});
        if (response.error) return response;
        if (typeof response.data !== "string" || response.data.length > 2000000) return {error:"state_type_schema"};
        const state = JSON.parse(response.data);
        if (state?.course?.id !== id && state?.course?.id !== String(id)) return {error:"state_identity_schema"};
        if (!Array.isArray(state.cm) || state.cm.length > 10000) return {error:"state_modules_schema"};
        for (const item of state.cm) {
          if (!item || typeof item !== "object" || typeof item.visible !== "boolean" || typeof item.uservisible !== "boolean" || typeof item.module !== "string") return {error:"module_schema"};
          if (item.visible !== true || item.uservisible !== true) continue;
          if (item.module === "assign") assignments++;
          if (materials.has(item.module)) resources++;
        }
      }
      return {status:"ok", courses_sampled:seen.size, assignments, resources, coverage:"visible_module_metadata_only"};
    } catch (_) { return {error:"request_failed"}; }
    finally { clearTimeout(timeout); }
  }, {origin:INPUT.origin, maxCourses:INPUT.maxCourses ?? 1});
  await verify();
  out(summary);
} catch (e) {
  const allowed = new Set(["profile_mismatch", "space_unavailable", "user_control", "page_unavailable", "ambiguous_page", "session_changed", "cdp_unavailable", "invalid_cdp_url", "browser_dependency_missing"]);
  const fallback = (cdpSession || INPUT.browserBackend === "cdp") ? "cdp_unavailable" : "ego_unavailable";
  out({error:e?.error_code === "EGO_TASK_SPACE_USER_IN_CONTROL" ? "user_control" : allowed.has(e.message) ? e.message : fallback});
} finally {
  if (cdpSession) await cdpSession.close();
}
