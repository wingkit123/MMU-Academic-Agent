function out(value) { console.log("MMU_SESSION:" + JSON.stringify(value)); }
function approvedUserSpace(entry) {
  return entry.createdBy === "user" && entry.id === INPUT.approvedUserSpace?.id &&
    entry.profileId === INPUT.approvedUserSpace.profileId && entry.name === INPUT.name;
}
function allowedCreator(entry) { return entry.createdBy === "agent" || approvedUserSpace(entry); }
try {
  const entries = (await ego.listTaskSpaces()).taskSpaces.filter(s => s.name === INPUT.name);
  if (INPUT.action === "status") {
    if (entries.length !== 1) out({status:entries.length ? "ambiguous" : "missing"});
    else {
      const entry = entries[0];
      const inventory = (await ego.listTaskSpaces()).taskSpaces;
      const candidates = inventory.filter(s => s.id === entry.id || s.name === INPUT.name);
      if (candidates.length !== 1 || candidates[0].id !== entry.id || candidates[0].name !== INPUT.name ||
          candidates[0].profileId !== entry.profileId || candidates[0].ownership !== entry.ownership ||
          candidates[0].createdBy !== entry.createdBy) out({status:"ambiguous"});
      else if ((INPUT.id != null && INPUT.id !== entry.id) ||
          (INPUT.profileId && INPUT.profileId !== entry.profileId) ||
          (await profiles()).filter(p => p.id === entry.profileId).length !== 1) out({status:"binding_mismatch"});
      else if (entry.ownership !== "agent") out({status:entry.createdBy === "user" ? "user_owned" : "handoff_required"});
      else out({status:allowedCreator(entry) ? "agent_control" : "unsupported_creator"});
    }
  } else {
    if (!entries.length) throw new Error("session_not_prepared");
    if (entries.length !== 1 || !allowedCreator(entries[0]) ||
        (INPUT.id != null && INPUT.id !== entries[0].id) ||
        (INPUT.profileId && INPUT.profileId !== entries[0].profileId)) throw new Error("space_mismatch");
    const profile = (await profiles()).filter(p => p.id === entries[0].profileId);
    if (profile.length !== 1) throw new Error("profile_not_unique");
    async function trustedPage(page) {
      try {
        const url = new URL(await page.url());
        return url.protocol === "https:" && url.origin === "https://ebwise.mmu.edu.my" && !url.username && !url.password;
      } catch (_) { return false; }
    }
    async function verifySpace(id, expectedOwnership = "agent") {
      if (!Number.isSafeInteger(id) || id < 1) throw new Error("space_mismatch");
      const spaces = (await ego.listTaskSpaces()).taskSpaces;
      const ids = spaces.filter(s => s.id === id), names = spaces.filter(s => s.name === INPUT.name);
      if (ids.length !== 1 || names.length !== 1 || ids[0] !== names[0] || ids[0].profileId !== profile[0].id || ids[0].createdBy !== entries[0].createdBy) throw new Error("space_mismatch");
      if (ids[0].ownership !== expectedOwnership) throw new Error("user_control");
    }
    if (INPUT.action === "claim") {
      const entry = entries[0];
      if (!approvedUserSpace(entry)) throw new Error("space_mismatch");
      await verifySpace(entry.id, "user");
      try {
        const task = await claimTaskSpace(entry.id);
        if (task.spaceId !== entry.id || task.ownership !== "agent") throw new Error("space_mismatch");
        await verifySpace(entry.id);
        const tabs = await task.tabs();
        const matches = tabs.filter(tab => {
          try {
            const url = new URL(tab.url);
            return url.protocol === "https:" && url.origin === "https://ebwise.mmu.edu.my" && !url.username && !url.password;
          } catch (_) { return false; }
        });
        if (matches.length > 1) throw new Error("ambiguous_page");
        if (matches.length === 1 && !matches[0].label) {
          await verifySpace(entry.id);
          const page = await task.adopt(matches[0].page);
          if (page.targetId !== matches[0].targetId) throw new Error("space_mismatch");
        }
        await verifySpace(entry.id);
        out({status:"agent_control"});
      } catch (_) { throw new Error("recovery_required"); }
    } else if (INPUT.action === "prepare") {
      if (entries[0].ownership !== "agent") throw new Error("user_control");
      const task = await taskSpace(entries[0].id);
      const expectedId = entries[0].id;
      if (task.spaceId !== expectedId) throw new Error("space_mismatch");
      await verifySpace(expectedId);
      const pages = await task.pages();
      const matches = [];
      for (const page of pages) {
        if (await trustedPage(page)) matches.push(page);
      }
      if (matches.length > 1) throw new Error("ambiguous_page");
      if (!matches.length) {
        if (pages.length !== 1) throw new Error("wrong_page");
        const url = await pages[0].url();
        if (url !== "about:blank" && url !== "chrome://new-tab-page/") throw new Error("wrong_page");
      }
      await verifySpace(expectedId);
      if (task.spaceId !== expectedId) throw new Error("space_mismatch");
      try { await task.handOff(); } catch (_) { throw new Error("recovery_required"); }
      out({status:"handed_off"});
    } else if (INPUT.action === "recover") {
      const expectedId = entries[0].id;
      await verifySpace(expectedId);
      const task = await taskSpace(expectedId);
      const pages = await task.pages();
      if (pages.length !== 1) throw new Error("wrong_page");
      const current = await pages[0].url();
      if (current !== "about:blank" && current !== "chrome://new-tab-page/") throw new Error("wrong_page");
      await verifySpace(expectedId);
      if (task.spaceId !== expectedId) throw new Error("space_mismatch");
      try { await task.handOff(); } catch (_) { throw new Error("recovery_required"); }
      out({status:"handed_off"});
    } else if (INPUT.action === "resume") {
      if (entries.length !== 1 || !["agentDelegatedToUser", "agent"].includes(entries[0].ownership)) throw new Error("not_waiting_for_user");
      const delegated = entries[0].ownership === "agentDelegatedToUser";
      const expectedId = entries[0].id;
      await verifySpace(expectedId, delegated ? "agentDelegatedToUser" : "agent");
      let task;
      try { task = delegated ? await takeOverTaskSpace(expectedId) : await taskSpace(expectedId); }
      catch (_) { if (delegated) throw new Error("recovery_required"); throw _; }
      if (task.spaceId !== expectedId) throw new Error(delegated ? "recovery_required" : "space_mismatch");
      try {
        await verifySpace(task.spaceId);
        let page = delegated ? task.userPage() : null;
        if (!delegated) {
          const matches = [];
          for (const candidate of await task.pages()) {
            if (await trustedPage(candidate)) matches.push(candidate);
          }
          if (matches.length !== 1) throw new Error(matches.length ? "ambiguous_page" : "wrong_page");
          page = matches[0];
        }
        if (!page || !await trustedPage(page)) throw new Error("wrong_page");
        const selectedTargetId = page.targetId;
        if (typeof selectedTargetId !== "string" || !selectedTargetId) throw new Error("space_mismatch");
        const managed = await task.pages();
        if (managed.some(p => p.label === page.label && p.targetId !== selectedTargetId)) throw new Error("space_mismatch");
        if (!managed.some(p => p.targetId === selectedTargetId)) {
          for (const candidate of managed) {
            if (await trustedPage(candidate)) throw new Error("ambiguous_page");
          }
          if (!await trustedPage(page)) throw new Error("wrong_page");
          await verifySpace(task.spaceId);
          if (page.targetId !== selectedTargetId) throw new Error("space_mismatch");
          try { page = await task.adopt(page); } catch (_) { throw new Error("recovery_required"); }
          if (page.targetId !== selectedTargetId) throw new Error("recovery_required");
        }
        let count = 0;
        for (const candidate of await task.pages()) {
          if (await trustedPage(candidate)) {
            if (candidate.targetId !== selectedTargetId) throw new Error("ambiguous_page");
            count++;
          }
        }
        if (count !== 1) throw new Error("ambiguous_page");
        if (task.spaceId !== expectedId || page.targetId !== selectedTargetId) throw new Error("space_mismatch");
        await verifySpace(expectedId);
      } catch (error) {
        if (delegated) {
          try { if (task.spaceId !== expectedId) throw new Error("space_mismatch"); await verifySpace(expectedId); await task.handOff(); }
          catch (_) { throw new Error("recovery_required"); }
        }
        throw error;
      }
      out({status:"agent_control"});
    } else throw new Error("invalid_action");
  }
} catch (e) {
  const safe = new Set(["profile_not_unique", "space_mismatch", "session_not_prepared", "user_control", "wrong_page", "not_waiting_for_user", "invalid_action", "ambiguous_page", "recovery_required"]);
  out({error:safe.has(e.message) ? e.message : "ego_unavailable"});
}
