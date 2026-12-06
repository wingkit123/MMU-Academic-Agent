try {
  const spaces = (await ego.listTaskSpaces()).taskSpaces;
  const source = spaces.filter(s => s.id === 2);
  const target = spaces.filter(s => s.id === INPUT.id);
  const names = spaces.filter(s => s.name === INPUT.name);
  if (source.length !== 1 || source[0].createdBy !== "user" || source[0].profileId !== INPUT.profileId || target.length !== 1 || names.length !== 1 || target[0] !== names[0] || target[0].profileId !== INPUT.profileId || target[0].createdBy !== "agent" || !["agent", "agentDelegatedToUser", "user"].includes(target[0].ownership)) throw Error("unavailable");
  const delegated = target[0].ownership === "agentDelegatedToUser";
  const claimed = target[0].ownership === "user";
  if (claimed) throw Error("finished_space_unavailable");
  async function verify(expected) {
    const entries = (await ego.listTaskSpaces()).taskSpaces;
    const src = entries.filter(s => s.id === 2), ids = entries.filter(s => s.id === INPUT.id), named = entries.filter(s => s.name === INPUT.name);
    return src.length === 1 && src[0].createdBy === "user" && src[0].profileId === INPUT.profileId && ids.length === 1 && named.length === 1 && ids[0] === named[0] && ids[0].profileId === INPUT.profileId && ids[0].createdBy === "agent" && ids[0].ownership === expected;
  }
  if (!await verify(target[0].ownership)) throw Error("unavailable");
  const task = delegated ? await takeOverTaskSpace(INPUT.id) : await taskSpace(INPUT.id);
  if (task.spaceId !== INPUT.id || task.ownership !== "agent" || !await verify("agent")) throw Error("unavailable");
  let status = "agent_control";
  try {
    function isMoodle(value) { const u = new URL(value); return u.protocol === "https:" && u.origin === "https://ebwise.mmu.edu.my" && !u.username && !u.password; }
    async function moodleTabs() {
      const tabs = await task.tabs();
      if (!Array.isArray(tabs)) throw Error("unavailable");
      return tabs.filter(t => isMoodle(t.url));
    }
    let selected = delegated ? task.userPage() : null;
    if (delegated) {
      if (!selected || !isMoodle(await selected.url())) throw Error("wrong_page");
      if ((await moodleTabs()).length !== 1) throw Error("ambiguous_page");
      const managed = await task.pages();
      for (const page of managed) {
        if (page.label === selected.label) continue;
        if (isMoodle(await page.url())) throw Error("ambiguous_page");
      }
      if (!isMoodle(await selected.url())) throw Error("wrong_page");
      if (!managed.some(p => p.label === selected.label)) {
        if (!await verify("agent")) throw Error("unavailable");
        if ((await moodleTabs()).length !== 1 || !isMoodle(await selected.url())) throw Error("wrong_page");
        selected = await task.adopt(selected);
      }
    }
    const pages = await task.pages();
    const matches = [];
    for (const page of pages) { if (isMoodle(await page.url())) matches.push(page); }
    const allMatches = await moodleTabs();
    if (matches.length !== 1 || allMatches.length !== 1 || !allMatches[0].label || allMatches[0].label !== matches[0].label || (delegated && (matches[0].label !== selected.label || !isMoodle(await selected.url()))) || task.ownership !== "agent" || !await verify("agent")) throw Error("wrong_page");
  } catch (_) {
    if (delegated && await verify("agent")) { await task.handOff(); status = await verify("agentDelegatedToUser") ? "user_control" : "uncertain"; }
    else status = "uncertain";
  }
  console.log("MMU_SHARED_RESUME:" + JSON.stringify({status}));
} catch (e) { console.log("MMU_SHARED_RESUME:" + JSON.stringify({status:e?.message === "finished_space_unavailable" ? "finished_space_unavailable" : "uncertain"})); }
