function out(x) { console.log("MMU_SHARED:" + JSON.stringify(x)); }
try {
  if (!/^MMU Academic shared-[0-9a-f]{32}$/.test(INPUT.name)) throw new Error("invalid_arguments");
  const spaces = (await ego.listTaskSpaces()).taskSpaces;
  const source = spaces.filter(s => s.id === 2);
  if (source.length !== 1 || source[0].createdBy !== "user" || source[0].profileId !== INPUT.profileId || spaces.some(s => s.name === INPUT.name)) throw new Error("space_mismatch");
  const task = await taskSpace(INPUT.name, {profileId:INPUT.profileId});
  const actual = (await ego.listTaskSpaces()).taskSpaces.filter(s => s.id === task.spaceId);
  if (actual.length !== 1 || actual[0].id === 2 || actual[0].name !== INPUT.name || actual[0].profileId !== INPUT.profileId || actual[0].createdBy !== "agent" || actual[0].ownership !== "agent") throw new Error("space_mismatch");
  out({status:"created", id:actual[0].id});
} catch (_) { out({error:"space_unavailable"}); }
