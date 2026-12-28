import assert from "node:assert/strict";
import {fetchDeepGroup, runDeepFetch} from "../mmu_agent/ego_deep_fetch.mjs";
import {setTimeout as wait} from "node:timers/promises";

const origin = "https://example.invalid";
const batch = [1,2,3].map(quizId => ({op:"quiz_detail", quizId}));
let active = 0, peak = 0, calls = 0;
const page = {async evaluate(fn, args) {
  assert.equal(fn, runDeepFetch);
  assert.equal(args.origin, origin);
  assert.equal(args.localSession, "guard");
  peak = Math.max(peak, ++active);
  await wait(60 - args.quizId * 10);
  active--;
  return {data:args.quizId};
}};
const run = (target, jobs = batch, mode = "cdp") =>
  fetchDeepGroup(target, {batch:jobs}, origin, "guard", () => wait(1), mode);
assert.deepEqual(await run(page), {data:{items:[1,2,3]}});
assert.equal(peak, 1);
assert.equal((await run(page, [...batch,...batch])).error, "invalid_response");
assert.equal((await run(page, batch, "ego")).error, "invalid_response");
const failed = await run({async evaluate() {
  if (++calls === 2) return {error:"rate_limited"};
  active++;
  await wait(30);
  active--;
  return {data:1};
}});
assert.deepEqual(failed, {error:"rate_limited"});
assert.equal(calls, 2);
assert.equal(active, 0);
const evalErr = await run({async evaluate() { throw new TypeError("boom"); }});
assert.equal(evalErr.error, "request_failed");
assert.equal(evalErr.transport?.stage, "deep_fetch_eval");
assert.equal(evalErr.transport?.op, "quiz_detail");
globalThis.location = new URL(origin);
globalThis.M = {cfg:{sesskey:"synthetic"}};
globalThis.document = {};
let reads = 0;
globalThis.fetch = async () => { reads++; return {status:429}; };
assert.equal((await runDeepFetch({origin, op:"discussion_post", discussionId:1})).error, "rate_limited");
assert.equal(reads, 1);
