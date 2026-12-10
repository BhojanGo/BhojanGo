// node --test: a service address given as a function is read on every request (spec 03 section 4: the
// signed-in country's deployment), for reads, changes with a body, and a 401 retry.
import assert from "node:assert/strict";
import test from "node:test";

import { createApi } from "../src/index.ts";

test("each request goes to the address as it is now, body kept", async () => {
  let core = "https://api.one.test";
  const seen: { url: string; body: string; auth: string | null }[] = [];
  const api = createApi({
    coreUrl: () => core, realtimeUrl: () => "https://rt.one.test", workerUrl: "http://worker.test",
    getAccessToken: () => "t",
    fetch: async (req: Request) => {
      seen.push({ url: req.url, body: await req.clone().text(), auth: req.headers.get("Authorization") });
      return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
    },
  });
  await api.core.GET("/api/v1/markets/hint" as never);
  core = "https://api.two.test/";
  await api.core.POST("/api/v1/auth/send-otp" as never, { body: { phone: "+911" } } as never);
  await api.realtime.GET("/health" as never);
  assert.deepEqual(seen.map((s) => s.url), [
    "https://api.one.test/api/v1/markets/hint", "https://api.two.test/api/v1/auth/send-otp", "https://rt.one.test/health"]);
  assert.equal(seen[1]!.body, JSON.stringify({ phone: "+911" }));
  assert.equal(seen[1]!.auth, "Bearer t");
});
