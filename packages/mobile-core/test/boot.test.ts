// node --test (R62): the cold start never waits for ever. The splash waits while the session status is "loading"; the
// start-up check gives it at most bootWaitMs (BOOT_WAIT_MS in the apps), with a hanging network, no network or a hung
// store, and a stored session is never dropped because something was slow: it stays stored and takes over when it answers.
import assert from "node:assert/strict";
import test from "node:test";

import { BOOT_WAIT_MS, bootLog, setBootSink } from "../src/boot.ts";
import type { Deployment } from "../src/deployment.ts";
import { RefreshTimeoutError } from "../src/refresh.ts";
import { createSessionCore, fetchWithin, SESSION_KEYS } from "../src/session-core.ts";

const US: Deployment = {
  code: "US", name: "US", phone_code: "+1", currency: "USD", web: "https://www.us.test", admin: "https://admin.us.test", api: "https://api.us.test", realtime: "https://rt.us.test",
};
const IN: Deployment = { ...US, code: "IN", name: "IN", phone_code: "+91", currency: "INR", api: "https://api.in.test", realtime: "https://rt.in.test" };
const ACCESS = `h.${btoa(JSON.stringify({ country: "US" })).replace(/=+$/, "")}.sig`;
const OPAQUE = "opaque-access-token"; // no country claim: a session stored before R61 (its market is asked of the servers)
const WAIT = 200; // the apps' BOOT_WAIT_MS, shortened

const lines: string[] = [];
setBootSink((l) => lines.push(l));

type Net = "up" | "hang" | "offline";

function phone(o: { net: () => Net; stored?: boolean; market?: boolean; access?: string; expired?: boolean; refresh?: "ok" | "timeout" }) {
  const store = new Map<string, string>();
  if (o.stored !== false) {
    store.set(SESSION_KEYS.access, o.access ?? ACCESS);
    store.set(SESSION_KEYS.refresh, "refresh-token-1");
    if (o.market !== false) store.set(SESSION_KEYS.market, "US");
  }
  let storeHangs = false;
  let releaseStore: () => void = () => undefined;
  const storeGate = new Promise<void>((r) => (releaseStore = r));
  let expired = o.expired ?? false;
  const answer = async (url: string, auth: string | null): Promise<Response> => {
    const net = o.net();
    if (net === "offline") throw new TypeError("Network request failed");
    if (net === "hang") return new Promise<Response>(() => undefined);
    if (url.endsWith("/auth/refresh")) {
      if (o.refresh === "timeout") throw new RefreshTimeoutError(15000);
      expired = false;
      return new Response(JSON.stringify({ access_token: ACCESS, refresh_token: "refresh-token-2" }), { status: 200 });
    }
    if (!auth || expired) return new Response(JSON.stringify({ detail: "Not signed in" }), { status: 401 });
    return new Response(JSON.stringify({ id: "user-1", country: "US" }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const core = createSessionCore({
    deployments: [US, IN],
    store: {
      getItemAsync: async (k) => {
        if (storeHangs) await storeGate;
        return store.get(k) ?? null;
      },
      setItemAsync: async (k, v) => void store.set(k, v),
      deleteItemAsync: async (k) => void store.delete(k),
    },
    workerUrl: "https://worker.test",
    language: async () => "en-US",
    apiFetch: (req) => answer(req.url, req.headers.get("Authorization")),
    fetch: (url, init) => answer(url, new Headers(init?.headers).get("Authorization")),
    bootWaitMs: WAIT,
  });
  return { core, store, hangStore: () => (storeHangs = true), releaseStore };
}

const timed = async (p: Promise<unknown>) => {
  const t = Date.now();
  await p;
  return Date.now() - t;
};
const until = async (ok: () => boolean, ms = 3000) => {
  const end = Date.now() + ms;
  while (!ok() && Date.now() < end) await new Promise((r) => setTimeout(r, 10));
  assert.ok(ok(), "condition not reached in time");
};

test("the apps' cap leaves the offline screen within 5 s", () => {
  assert.ok(BOOT_WAIT_MS <= 4500, "BOOT_WAIT_MS plus a first frame stays under 5 s");
});

test("a stored session and a hanging network: the start-up check gives up the splash at the cap, the session stays", async () => {
  let net: Net = "hang";
  const p = phone({ net: () => net });
  const ms = await timed(p.core.useSession.getState().initialize());
  assert.ok(ms < WAIT + 150, `initialize waited ${ms} ms`);
  const s = p.core.useSession.getState();
  assert.equal(s.status, "unreachable");
  assert.equal((s.failure as Error).name, "BootWaitError");
  assert.equal(p.store.get(SESSION_KEYS.access), ACCESS, "the stored session is kept");
  assert.equal(p.store.get(SESSION_KEYS.refresh), "refresh-token-1");
  // Retry once the network is back: signed in with the same session
  net = "up";
  await p.core.useSession.getState().initialize();
  assert.equal(p.core.useSession.getState().status, "signed-in");
  assert.equal(p.core.useSession.getState().user?.id, "user-1");
});

test("no network: signed in or not, the status leaves loading at once (well within 5 s)", async () => {
  const signedIn = phone({ net: () => "offline" });
  const ms = await timed(signedIn.core.useSession.getState().initialize());
  assert.ok(ms < 5000);
  assert.equal(signedIn.core.useSession.getState().status, "unreachable");
  assert.equal(signedIn.store.get(SESSION_KEYS.access), ACCESS, "kept");

  const signedOut = phone({ net: () => "offline", stored: false });
  await signedOut.core.useSession.getState().initialize();
  assert.equal(signedOut.core.useSession.getState().status, "signed-out");
});

test("a late answer after the cap replaces 'unreachable' (the person ends up signed in without pressing Retry)", async () => {
  let net: Net = "hang";
  let release: (r: Response) => void = () => undefined;
  const p = phone({ net: () => net });
  // the first /users/me hangs until released: the check is still running when the cap shows "unreachable"
  const core = createSessionCore({
    deployments: [US, IN], store: { getItemAsync: async (k) => p.store.get(k) ?? null, setItemAsync: async () => undefined, deleteItemAsync: async () => undefined },
    workerUrl: "w", language: async () => null, bootWaitMs: WAIT,
    apiFetch: () => new Promise<Response>((r) => (release = r)),
  });
  await core.useSession.getState().initialize();
  assert.equal(core.useSession.getState().status, "unreachable");
  net = "up";
  release(new Response(JSON.stringify({ id: "user-1", country: "US" }), { status: 200, headers: { "content-type": "application/json" } }));
  await until(() => core.useSession.getState().status === "signed-in");
});

test("an expired access token whose refresh times out: unreachable, the stored session kept (never signed out)", async () => {
  const p = phone({ net: () => "up", expired: true, refresh: "timeout" });
  await p.core.useSession.getState().initialize();
  const s = p.core.useSession.getState();
  assert.equal(s.status, "unreachable");
  assert.equal(p.store.get(SESSION_KEYS.access), ACCESS);
  assert.equal(p.store.get(SESSION_KEYS.refresh), "refresh-token-1");
  assert.ok(s.accessToken, "still signed in on this phone");
});

test("a session stored before R61 (market unknown) and a hanging network: the market check times out, the session stays", async () => {
  const p = phone({ net: () => "hang", market: false, access: OPAQUE });
  const ms = await timed(p.core.useSession.getState().initialize());
  assert.ok(ms < WAIT + 150);
  assert.equal(p.core.useSession.getState().status, "unreachable");
  assert.equal(p.store.get(SESSION_KEYS.access), OPAQUE);
});

test("fetchWithin: a request that hangs fails on time and is aborted", async () => {
  let signal: AbortSignal | undefined;
  const f = fetchWithin((_u, init) => {
    signal = init?.signal ?? undefined;
    return new Promise<Response>(() => undefined);
  }, 30);
  await assert.rejects(f("https://api.us.test/x"), { name: "RequestTimeoutError" });
  assert.equal(signal?.aborted, true);
});

test("a hung store read: signed out for now at the cap; the stored session takes over when the read answers, nothing deleted", async () => {
  const p = phone({ net: () => "up" });
  p.hangStore();
  const ms = await timed(p.core.useSession.getState().initialize());
  assert.ok(ms < WAIT + 150);
  assert.equal(p.core.useSession.getState().status, "signed-out");
  assert.equal(p.store.get(SESSION_KEYS.access), ACCESS, "nothing deleted");
  p.releaseStore();
  await until(() => p.core.useSession.getState().status === "signed-in");
});

test("the [boot] log names steps, never a token", async () => {
  lines.length = 0;
  const p = phone({ net: () => "up" });
  await p.core.useSession.getState().initialize();
  bootLog("fonts", "ready");
  assert.ok(lines.some((l) => /^\[boot\] \+\d+ms session stored$/.test(l)), lines.join("\n"));
  assert.ok(lines.some((l) => /^\[boot\] \+\d+ms session signed-in in \d+ms$/.test(l)), lines.join("\n"));
  assert.ok(lines.every((l) => !l.includes(ACCESS) && !l.includes("refresh-token")));
});
