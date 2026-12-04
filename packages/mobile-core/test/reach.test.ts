// node --test: R55 (the r54 review): when is BhojanGo "unreachable" (the offline bar, Pay waits) and when is it back.
import assert from "node:assert/strict";
import test from "node:test";

import { RequestTimeoutError } from "../src/load.ts";
import { reachFetch, unreachable } from "../src/reach.ts";

test("no answer is offline; any answer from BhojanGo (even a refusal or a 500) is online; a gateway's 502-504 is offline", () => {
  assert.equal(unreachable({ error: new TypeError("Network request failed") }), true);
  assert.equal(unreachable({ error: new RequestTimeoutError(8000) }), true);
  assert.equal(unreachable({ status: 200 }), false);
  assert.equal(unreachable({ status: 404 }), false);
  assert.equal(unreachable({ status: 500 }), false);
  for (const s of [502, 503, 504]) assert.equal(unreachable({ status: s }), true);
});

test("the API fetch reports each outcome; a caller's own abort says nothing", async () => {
  const seen: boolean[] = [];
  const req = new Request("http://api.test/x");
  const ok = reachFetch(async () => new Response("{}", { status: 200 }), (o) => seen.push(o));
  await ok(req);
  const down = reachFetch(async () => { throw new TypeError("Network request failed"); }, (o) => seen.push(o));
  await assert.rejects(down(req));
  const aborted = reachFetch(async () => { throw Object.assign(new Error("aborted"), { name: "AbortError" }); }, (o) => seen.push(o));
  await assert.rejects(aborted(req));
  const gateway = reachFetch(async () => new Response("", { status: 503 }), (o) => seen.push(o));
  await gateway(req);
  assert.deepEqual(seen, [false, true, true]);
});
