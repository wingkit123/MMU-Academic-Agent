try {
  const entries = (await ego.listTaskSpaces()).taskSpaces.filter(s => s.id === 2);
  if (entries.length !== 1 || entries[0].createdBy !== "user" || entries[0].profileId !== INPUT.profileId) throw new Error("space_mismatch");
  if (entries[0].ownership === "agent") {
    const task = await taskSpace(2);
    await task.finish({keep:"all"});
    console.log("MMU_FINISH:" + JSON.stringify({status:"returned"}));
  } else if (["user", "agentDelegatedToUser"].includes(entries[0].ownership)) {
    console.log("MMU_FINISH:" + JSON.stringify({status:"user_control"}));
  } else throw new Error("space_mismatch");
} catch (_) { console.log("MMU_FINISH:" + JSON.stringify({status:"failed"})); }
