try {
  const spaces = (await ego.listTaskSpaces()).taskSpaces;
  const source = spaces.filter(s => s.id === 2), target = spaces.filter(s => s.id === INPUT.id), names = spaces.filter(s => s.name === INPUT.name);
  if (source.length !== 1 || source[0].createdBy !== "user" || source[0].profileId !== INPUT.profileId || target.length !== 1 || names.length !== 1 || target[0] !== names[0] || target[0].profileId !== INPUT.profileId || target[0].createdBy !== "agent" || target[0].ownership !== "agent") throw Error("unavailable");
  const task = await taskSpace(INPUT.id);
  if (task.spaceId !== INPUT.id || task.ownership !== "agent") throw Error("unavailable");
  const pages = await task.pages();
  if (pages.length !== 1 || !["about:blank", "chrome://new-tab-page/"].includes(await pages[0].url())) throw Error("unavailable");
  const before = (await ego.listTaskSpaces()).taskSpaces;
  const beforeSource = before.filter(s => s.id === 2), beforeIds = before.filter(s => s.id === INPUT.id), beforeNames = before.filter(s => s.name === INPUT.name);
  if (beforeSource.length !== 1 || beforeSource[0].createdBy !== "user" || beforeSource[0].profileId !== INPUT.profileId || beforeIds.length !== 1 || beforeNames.length !== 1 || beforeIds[0] !== beforeNames[0] || beforeIds[0].profileId !== INPUT.profileId || beforeIds[0].createdBy !== "agent" || beforeIds[0].ownership !== "agent") throw Error("unavailable");
  await task.handOff();
  const after = (await ego.listTaskSpaces()).taskSpaces;
  const ids = after.filter(s => s.id === INPUT.id), afterNames = after.filter(s => s.name === INPUT.name), afterSource = after.filter(s => s.id === 2);
  if (afterSource.length !== 1 || afterSource[0].createdBy !== "user" || afterSource[0].profileId !== INPUT.profileId || ids.length !== 1 || afterNames.length !== 1 || ids[0] !== afterNames[0] || ids[0].profileId !== INPUT.profileId || ids[0].createdBy !== "agent" || ids[0].ownership !== "agentDelegatedToUser") throw Error("unavailable");
  console.log('MMU_SHARED_HANDOFF:{"status":"handed_off"}');
} catch (_) { console.log('MMU_SHARED_HANDOFF:{"status":"uncertain"}'); }
