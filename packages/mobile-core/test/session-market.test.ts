// node --test (R61): a session stays on the server (market) that issued its tokens, whatever the phone says.
// Two fake servers (US, IN) that each know only their own tokens; the session core runs against them with an in-memory
// SecureStore. "Restart" = a new core over the same store. The sign-in screen's country (device signals) is chooseCountry.
import assert from "node:assert/strict";
import test from "node:test";

import { createSessionCore, restoreMarket, SESSION_KEYS, tokenCountry } from "../src/session-core.ts";
import type { Deployment } from "../src/deployment.ts";

const dep = (code: string, host: string, phone: string): Deployment => ({
  code, name: code, phone_code: phone, currency: "X", web: `https://www.${host}`, admin: `https://admin.${host}`, api: `https://api.${host}`, realtime: `https://rt.${host}`,
});
const US = dep("US", "us.test", "+1");
const IN = dep("IN", "in.test", "+91");
const LIST = [US, IN]; // the US first: an app with nothing stored starts there

const jwt = (country: string | null, n: string) =>
  `h.${btoa(JSON.stringify(country ? { country, n } : { n })).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_")}.sig`;

interface Server {
  code: string;
  access: Set<string>;
  refresh: Map<string, string>; // refresh token -> its country
  authed: number; // requests that carried a token
  seen: string[];
  down: boolean;
  gate?: Promise<void>; // holds signed-out answers back (a late 401)
  loggedOut: string[]; // access tokens a logout revoked
}

function world() {
  const servers: Record<string, Server> = {};
  for (const d of LIST) servers[d.code] = { code: d.code, access: new Set(), refresh: new Map(), authed: 0, seen: [], down: false, loggedOut: [] };
  let n = 0;
  const issue = (code: string, claim = true) => {
    n += 1;
    const s = servers[code]!;
    const access = claim ? jwt(code, `a${n}`) : `opaque-access-${code}-${n}`;
    const refresh = `refresh-${code}-${n}`;
    s.access.add(access);
    s.refresh.set(refresh, code);
    return { access_token: access, refresh_token: refresh };
  };
  const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  const serve = async (url: string, method: string, auth: string | null, body: string | null): Promise<Response> => {
    const d = LIST.find((x) => url.startsWith(x.api));
    if (!d) throw new TypeError("Network request failed");
    const s = servers[d.code]!;
    if (s.down) throw new TypeError("Network request failed");
    const path = url.slice(d.api.length).split("?")[0]!;
    s.seen.push(`${method} ${path}`);
    const token = auth?.replace(/^Bearer /, "") ?? null;
    if (token) s.authed += 1;
    if (path === "/api/v1/auth/refresh") {
      const rt = (JSON.parse(body ?? "{}") as { refresh_token?: string }).refresh_token ?? "";
      if (!s.refresh.has(rt)) return json(401, { detail: "invalid refresh token" });
      s.refresh.delete(rt); // single use
      return json(200, issue(d.code));
    }
    if (path === "/api/v1/auth/send-otp") {
      const c = (JSON.parse(body ?? "{}") as { phone?: string }).phone?.startsWith("+91") ? "IN" : "US";
      if (c !== d.code) return json(409, { code: "wrong_country", country: c, detail: { code: "wrong_country", message: "other country" } });
      return json(200, { sent: true });
    }
    if (path === "/api/v1/auth/phone") return json(200, issue(d.code));
    if (path === "/api/v1/auth/logout") {
      if (!token || !s.access.has(token)) return json(401, { detail: "Not signed in" });
      s.loggedOut.push(token);
      return new Response(null, { status: 204 });
    }
    if (!token || !s.access.has(token)) {
      if (!token && s.gate) await s.gate;
      return json(401, { detail: "Not signed in" });
    }
    if (path === "/api/v1/users/me") return json(200, { id: `user-${d.code}`, country: d.code });
    return json(200, { ok: true, server: d.code });
  };
  const store = new Map<string, string>();
  const secure = {
    getItemAsync: async (k: string) => store.get(k) ?? null,
    setItemAsync: async (k: string, v: string) => void store.set(k, v),
    deleteItemAsync: async (k: string) => void store.delete(k),
  };
  const core = () => createSessionCore({
    deployments: LIST, store: secure, workerUrl: "https://worker.test", language: async () => "en-US",
    apiFetch: async (req: Request) => serve(req.url, req.method, req.headers.get("Authorization"),
      req.method === "GET" || req.method === "HEAD" ? null : await req.text()),
    fetch: async (url: string, init?: RequestInit) => serve(url, init?.method ?? "GET",
      new Headers(init?.headers).get("Authorization"), (init?.body as string | undefined) ?? null),
  });
  return { servers, issue, store, core };
}

const ping = async (c: ReturnType<ReturnType<typeof world>["core"]>) =>
  (await c.api.core.GET("/api/v1/orders" as never)).data as { server?: string } | undefined;

for (const [account, device] of [["IN", "US"], ["US", "IN"]] as const) {
  test(`an ${account} account on a phone set to ${device}: requests, a restart and a refresh all stay on ${account}`, async () => {
    const w = world();
    let c = w.core();
    await c.useSession.getState().initialize();
    c.useSession.getState().chooseCountry(device); // the sign-in screen's detected country (the phone's GPS, SIM, language)
    assert.equal(c.activeCountry(), device);
    await c.useSession.getState().adopt(w.issue(account), account);
    c.useSession.getState().chooseCountry(device); // the sign-in screen again (still mounted while the session is stored)
    assert.equal(c.activeCountry(), account);
    assert.equal(c.useSession.getState().status, "signed-in");
    assert.equal((await ping(c))?.server, account);
    assert.equal(w.store.get(SESSION_KEYS.market), account, "the market is stored with the tokens");

    // restart: the stored market decides, before and after the device's country is chosen
    c = w.core();
    c.useSession.getState().chooseCountry(device);
    await c.useSession.getState().initialize();
    c.useSession.getState().chooseCountry(device);
    assert.equal(c.useSession.getState().status, "signed-in");
    assert.equal(c.activeCountry(), account);
    assert.equal((await ping(c))?.server, account);

    // the access token expires: the 401 refreshes at the account's own server and the request goes through there
    w.servers[account]!.access.clear();
    assert.equal((await ping(c))?.server, account);
    assert.equal(c.useSession.getState().status, "signed-in");
    assert.equal(w.store.get(SESSION_KEYS.market), account, "stored again with the new tokens");
    assert.ok(w.servers[account]!.seen.includes("POST /api/v1/auth/refresh"));
    assert.equal(w.servers[device]!.authed, 0, "no token ever went to the other market's server");
    assert.ok(!w.servers[device]!.seen.includes("POST /api/v1/auth/refresh"));
  });
}

test("the QA-link race: the sign-in screen choosing the phone's country while a session is being stored cannot move it", async () => {
  const w = world();
  const c = w.core();
  await c.useSession.getState().initialize();
  c.useSession.getState().chooseCountry("US");
  const storing = c.useSession.getState().adopt(w.issue("IN"), "IN");
  c.useSession.getState().chooseCountry("US"); // the sign-in screen mounting mid-adopt (before R61: the session went to the US server)
  await storing;
  assert.equal(c.useSession.getState().status, "signed-in");
  assert.equal(c.activeCountry(), "IN");
  assert.equal(w.store.get(SESSION_KEYS.market), "IN");
  assert.equal(w.servers.US!.authed, 0);
});

test("a late 401 of a signed-out request never ends the session stored meanwhile", async () => {
  const w = world();
  const c = w.core();
  await c.useSession.getState().initialize();
  let open!: () => void;
  w.servers.US!.gate = new Promise<void>((r) => { open = r; });
  const signedOutRequest = c.api.core.GET("/api/v1/me/addresses" as never); // to the US server, no token: answered late
  await c.useSession.getState().adopt(w.issue("IN"), "IN");
  open();
  await signedOutRequest;
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(w.servers.US!.authed, 0, "the late 401 is not retried with the new session's token at the other server");
  assert.equal(c.useSession.getState().status, "signed-in");
  assert.ok(c.useSession.getState().accessToken);
  assert.equal(w.store.get(SESSION_KEYS.market), "IN");
});

test("a refused refresh at the session's own server signs out; a server that is down does not", async () => {
  const w = world();
  const c = w.core();
  await c.useSession.getState().initialize();
  await c.useSession.getState().adopt(w.issue("IN"), "IN");
  w.servers.IN!.down = true;
  w.servers.IN!.access.clear();
  await ping(c).catch(() => undefined);
  assert.equal(c.useSession.getState().status, "signed-in", "no answer is not a refusal");
  w.servers.IN!.down = false;
  w.servers.IN!.refresh.clear();
  await ping(c);
  await new Promise((r) => setTimeout(r, 20)); // the sign-out runs after the refused request answers
  assert.equal(c.useSession.getState().status, "signed-out");
  assert.equal(w.store.get(SESSION_KEYS.access), undefined);
  assert.equal(w.store.get(SESSION_KEYS.market), undefined);
});

test("sign-in: a wrong_country answer moves to the number's country, and the session is stored with that market", async () => {
  const w = world();
  const c = w.core();
  await c.useSession.getState().initialize();
  c.useSession.getState().chooseCountry("US");
  const went = await c.useSession.getState().sendCode("+919000000301", "US");
  assert.equal(went, "IN");
  await c.useSession.getState().verifyCode("+919000000301", "123456", went);
  assert.equal(c.activeCountry(), "IN");
  assert.equal(w.store.get(SESSION_KEYS.market), "IN");
  c.useSession.getState().chooseCountry("US");
  assert.equal((await ping(c))?.server, "IN");
});

test("signed out, the sign-in screen's country decides; after sign-out it decides again", async () => {
  const w = world();
  const c = w.core();
  await c.useSession.getState().initialize();
  c.useSession.getState().chooseCountry("IN");
  assert.equal(c.activeCountry(), "IN");
  await c.useSession.getState().adopt(w.issue("US"), "US");
  assert.equal(c.activeCountry(), "US");
  await c.useSession.getState().signOut();
  assert.equal(c.activeCountry(), "IN", "back to the sign-in screen's choice");
  c.useSession.getState().pickCountry("US");
  assert.equal(c.activeCountry(), "US");
  assert.equal(c.useSession.getState().signedOutPick, "US");
});

test("migration: a stored session without a market takes the token's country claim, never the phone's", async () => {
  const w = world();
  const t = w.issue("IN");
  w.store.set(SESSION_KEYS.access, t.access_token);
  w.store.set(SESSION_KEYS.refresh, t.refresh_token);
  w.store.set(SESSION_KEYS.legacyMarket, "US"); // written by the old "active server" (could be the sign-in screen's)
  const c = w.core();
  c.useSession.getState().chooseCountry("US");
  await c.useSession.getState().initialize();
  assert.equal(c.useSession.getState().status, "signed-in");
  assert.equal(c.activeCountry(), "IN");
  assert.equal(w.store.get(SESSION_KEYS.market), "IN");
  assert.equal(w.store.get(SESSION_KEYS.legacyMarket), undefined);
});

test("migration without a claim: the server that knows the token decides (GET /users/me, then the refresh token)", async () => {
  // the access token still good
  let w = world();
  let t = w.issue("IN", false);
  w.store.set(SESSION_KEYS.access, t.access_token);
  w.store.set(SESSION_KEYS.refresh, t.refresh_token);
  let c = w.core();
  await c.useSession.getState().initialize();
  assert.equal(c.useSession.getState().status, "signed-in");
  assert.equal(w.store.get(SESSION_KEYS.market), "IN");

  // the access token expired: only the refresh token tells; its new tokens are kept
  w = world();
  t = w.issue("IN", false);
  w.servers.IN!.access.clear();
  w.store.set(SESSION_KEYS.access, t.access_token);
  w.store.set(SESSION_KEYS.refresh, t.refresh_token);
  c = w.core();
  await c.useSession.getState().initialize();
  assert.equal(c.useSession.getState().status, "signed-in");
  assert.equal(w.store.get(SESSION_KEYS.market), "IN");
  assert.notEqual(w.store.get(SESSION_KEYS.refresh), t.refresh_token, "the rotated refresh token is stored");
});

test("migration with no server answering keeps the session (unreachable, retried later); refused everywhere signs out", async () => {
  let w = world();
  let t = w.issue("IN", false);
  w.store.set(SESSION_KEYS.access, t.access_token);
  w.store.set(SESSION_KEYS.refresh, t.refresh_token);
  w.servers.US!.down = true;
  w.servers.IN!.down = true;
  let c = w.core();
  await c.useSession.getState().initialize();
  assert.equal(c.useSession.getState().status, "unreachable");
  assert.equal(w.store.get(SESSION_KEYS.access), t.access_token, "not signed out because the market was missing");
  w.servers.US!.down = false;
  w.servers.IN!.down = false;
  await c.useSession.getState().initialize(); // Retry
  assert.equal(c.useSession.getState().status, "signed-in");
  assert.equal(c.activeCountry(), "IN");

  w = world();
  t = w.issue("IN", false);
  w.servers.IN!.access.clear();
  w.servers.IN!.refresh.clear();
  w.store.set(SESSION_KEYS.access, t.access_token);
  w.store.set(SESSION_KEYS.refresh, t.refresh_token);
  c = w.core();
  await c.useSession.getState().initialize();
  assert.equal(c.useSession.getState().status, "signed-out");
});

test("a background task (session not started) finds the stored session's server", async () => {
  const w = world();
  const t = w.issue("IN");
  w.store.set(SESSION_KEYS.access, t.access_token);
  w.store.set(SESSION_KEYS.refresh, t.refresh_token);
  w.store.set(SESSION_KEYS.market, "IN");
  const c = w.core();
  assert.equal((await c.sessionDeployment())?.code, "IN");
  assert.equal(await c.useSession.getState().refresh() !== null, true, "the refresh goes to the IN server");
  assert.ok(w.servers.IN!.seen.includes("POST /api/v1/auth/refresh"));
});

test("tokenCountry reads the claim, and nothing else", () => {
  assert.equal(tokenCountry(jwt("IN", "x")), "IN");
  assert.equal(tokenCountry(jwt(null, "x")), null);
  assert.equal(tokenCountry("not-a-jwt"), null);
  assert.equal(tokenCountry(null), null);
});

test("restoreMarket asks the old stored country's server first", async () => {
  const asked: string[] = [];
  const r = await restoreMarket({
    list: LIST, access: "opaque", refresh: null, legacy: "IN",
    fetch: async (url) => { asked.push(url); return new Response("{}", { status: url.startsWith(IN.api) ? 200 : 401 }); },
  });
  assert.deepEqual(r, { code: "IN", how: "probe" });
  assert.deepEqual(asked, [`${IN.api}/api/v1/users/me`]);
});

test("sign-out with an expired access token: a sign-out step's refresh is used for the logout, and nothing is stored again", async () => {
  const w = world();
  const c = w.core();
  await c.useSession.getState().initialize();
  await c.useSession.getState().adopt(w.issue("IN"), "IN");
  w.servers.IN!.access.clear(); // expired
  c.beforeSignOut(async () => void (await c.api.core.DELETE("/api/v1/me/push-token" as never))); // refreshes on its 401
  await c.useSession.getState().signOut();
  assert.ok(w.servers.IN!.seen.includes("POST /api/v1/auth/refresh"));
  assert.equal(w.servers.IN!.loggedOut.length, 1, "the logout carried the refreshed token: the server ended the session");
  assert.equal(c.useSession.getState().status, "signed-out");
  for (const k of Object.values(SESSION_KEYS)) assert.equal(w.store.get(k), undefined, `${k} not stored again`);
});

test("a request that carried another session's token is not retried with the current one", async () => {
  const w = world();
  const c = w.core();
  await c.useSession.getState().initialize();
  await c.useSession.getState().adopt(w.issue("IN"), "IN");
  const now = c.useSession.getState().accessToken;
  assert.equal(await c.useSession.getState().refresh("an-older-token"), null);
  assert.equal(await c.useSession.getState().refresh(null), null);
  assert.equal(c.useSession.getState().accessToken, now);
  assert.equal(c.useSession.getState().status, "signed-in");
});
