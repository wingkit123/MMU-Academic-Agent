// Prototype only: the production bridge does not import this module.
export async function withStableAccount(expectedId, readSession, request) {
  if (!Number.isSafeInteger(expectedId) || expectedId <= 0) return {error:"account_unverified"};
  const before = readSession();
  if (!before || before.userId !== expectedId || typeof before.sesskey !== "string" || !before.sesskey) return {error:"account_unverified"};
  const initialKey = before.sesskey;
  let result;
  try { result = await request(); }
  catch (_) { return {error:"request_failed"}; }
  const after = readSession();
  if (!after || after.userId !== expectedId || after.sesskey !== initialKey) return {error:"session_changed"};
  return {data:result};
}
