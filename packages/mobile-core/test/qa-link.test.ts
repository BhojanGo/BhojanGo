// node --test: R60 QA test links. Parse, the environment gate, and that the source keeps the build-time guard.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { parseQaLink, qaLinkPath, qaRoute, runQaLink, type QaLinkDeps } from "../src/qa-link-core.ts";

const U = "3f2c9a10-1111-4222-8333-444455556666";
const R = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee";
const I1 = "11111111-2222-4333-8444-555555555555";
const I2 = "99999999-2222-4333-8444-555555555555";
const TOK = "eyJhbGciOi.payload.sig-nature";
const REF = "refresh_token-value-123";
const base = `bhojango://qa/open?screen=tracking-placed&token=${TOK}&refresh=${REF}&net=offline&country=IN&id=${U}&restaurant=${R}&items=${I1},${I2}`;

function fakes() {
  const calls: string[] = [];
  const deps: QaLinkDeps = {
    routes: { "tracking-placed": "/order/{id}", bag: "/bag", signin: "/sign-in" },
    setCountry: (c) => calls.push(`country:${c}`),
    adopt: async (t, c) => void calls.push(`adopt:${t.access_token}:${t.refresh_token}:${c}`),
    fillBag: async (r, items) => void calls.push(`bag:${r}:${items.join("+")}`),
    setOffline: (o) => calls.push(`offline:${o}`),
    navigate: (r) => calls.push(`go:${r}`),
  };
  return { calls, deps };
}

test("parses every parameter", () => {
  assert.deepEqual(parseQaLink(base), { screen: "tracking-placed", token: TOK, refresh: REF, net: "offline", country: "IN", id: U, restaurant: R, items: [I1, I2], tip: null });
  for (const s of ["bhojango-rider", "bhojango-partner"]) assert.ok(parseQaLink(base.replace("bhojango", s)));
});

test("defaults: online, no session, no country", () => {
  assert.deepEqual(parseQaLink("bhojango://qa/open?screen=signin"), { screen: "signin", token: null, refresh: null, net: "online", country: null, id: null, restaurant: null, items: [], tip: null });
});

test("malformed links are ignored", () => {
  const bad = [
    null, undefined, 42, "", "bhojango://qa/open", "bhojango://qa/open?", "bhojango://qa/open?token=x",
    "bhojango://qa/other?screen=bag", "bhojango://qa/open/x?screen=bag", "bhojango://home/open?screen=bag", "bhojango://qa/openx?screen=bag",
    "https://qa/open?screen=bag", "evil://qa/open?screen=bag", "bhojango://qa/open?screen=Bad_Screen",
    "bhojango://qa/open?screen=bag&token=abcdefgh", // token without refresh
    `bhojango://qa/open?screen=bag&token=a b&refresh=${REF}`,
    "bhojango://qa/open?screen=bag&net=maybe", "bhojango://qa/open?screen=bag&country=FR", "bhojango://qa/open?screen=bag&id=not%20an%20id",
    `bhojango://qa/open?screen=bag&items=${I1}`, // items without restaurant
    `bhojango://qa/open?screen=bag&restaurant=${R}&items=zz`, "bhojango://qa/open?screen=bag&screen=bag", "bhojango://qa/open?screen=%E0%A4%A",
  ];
  for (const u of bad) assert.equal(parseQaLink(u), null, String(u));
});

test("production: the link does nothing at all", async () => {
  for (const env of ["production", undefined, "", "prod", "staging"]) {
    const { calls, deps } = fakes();
    assert.equal(await runQaLink(base, env, deps), false);
    assert.deepEqual(calls, []);
  }
});

test("qa and local: the link stores the session, fills the bag, goes offline last, then navigates", async () => {
  for (const env of ["qa", "local"]) {
    const { calls, deps } = fakes();
    assert.equal(await runQaLink(base, env, deps), true);
    assert.deepEqual(calls, ["offline:false", `adopt:${TOK}:${REF}:IN`, `bag:${R}:${I1}+${I2}`, "offline:true", `go:/order/${U}`]);
  }
});

test("R61: a link with a session stores it with the link's country (never a separate country switch); one without picks the sign-in country", async () => {
  const { calls, deps } = fakes();
  assert.equal(await runQaLink("bhojango://qa/open?screen=signin&country=IN", "qa", deps), true);
  assert.deepEqual(calls, ["offline:false", "country:IN", "go:/sign-in"]);
});

test("R61: a partner link naming a restaurant (no items) picks that kitchen before the session; never with items, never without the hook", async () => {
  const { calls, deps } = fakes();
  deps.routes = { orders: "/orders" };
  deps.chooseKitchen = async (r) => void calls.push(`kitchen:${r}`);
  assert.equal(await runQaLink(`bhojango-partner://qa/open?screen=orders&token=${TOK}&refresh=${REF}&country=US&restaurant=${R}`, "qa", deps), true);
  assert.deepEqual(calls, ["offline:false", `kitchen:${R}`, `adopt:${TOK}:${REF}:US`, "go:/orders"]);
  const withItems = fakes();
  withItems.deps.chooseKitchen = async (r) => void withItems.calls.push(`kitchen:${r}`);
  await runQaLink(base, "qa", withItems.deps);
  assert.ok(!withItems.calls.some((c) => c.startsWith("kitchen:")));
  const none = fakes();
  none.deps.routes = { orders: "/orders" };
  assert.equal(await runQaLink(`bhojango-partner://qa/open?screen=orders&restaurant=${R}`, "qa", none.deps), true);
});

test("unknown screen, or a route that needs an id the link lacks, is ignored", async () => {
  const { calls, deps } = fakes();
  assert.equal(await runQaLink("bhojango://qa/open?screen=nope", "qa", deps), false);
  assert.equal(await runQaLink(`bhojango://qa/open?screen=tracking-placed&token=${TOK}&refresh=${REF}`, "qa", deps), false);
  assert.equal(await runQaLink("bhojango://qa/open?screen=constructor", "qa", deps), false);
  assert.deepEqual(calls, []);
  assert.equal(qaRoute(parseQaLink("bhojango://qa/open?screen=bag")!, deps.routes), "/bag");
});

test("the +native-intent hook sends only qa/open home", () => {
  for (const p of ["bhojango://qa/open?screen=bag", "/qa/open?screen=bag", "qa/open", "/qa/open"]) assert.equal(qaLinkPath(p), "/");
  for (const p of ["/bag", "/qa/openx", "/qa/other", "/order/qa/open"]) assert.equal(qaLinkPath(p), null);
});

test("source: the handler is required only behind the inlined EXPO_PUBLIC_APP_ENV literal; tokens are never logged", () => {
  const entry = readFileSync(new URL("../src/qa-link.ts", import.meta.url), "utf8");
  assert.match(entry, /process\.env\.EXPO_PUBLIC_APP_ENV === "qa" \|\| process\.env\.EXPO_PUBLIC_APP_ENV === "local" \? \(require\("\.\/qa-link-impl"\)/);
  assert.equal((entry.match(/qa-link-impl/g) ?? []).length, 2); // the type import and the guarded require
  for (const f of ["qa-link.ts", "qa-link-impl.ts", "qa-link-core.ts"]) {
    assert.doesNotMatch(readFileSync(new URL(`../src/${f}`, import.meta.url), "utf8"), /console\./, f);
  }
});

test("each app's route map (apps/<app>/lib/qa-routes.ts) is screens.json's link_screen, and every entry has a fixture", () => {
  const root = new URL("../../../", import.meta.url);
  const shots = JSON.parse(readFileSync(new URL("tools/mobile/screens.json", root), "utf8")) as { apps: Record<string, { screens: { id: string; fixture?: string | null; link_screen?: string | null; pre_login?: boolean }[] }> };
  for (const [app, v] of Object.entries(shots.apps)) {
    const file = readFileSync(new URL(`apps/${app}/lib/qa-routes.ts`, root), "utf8");
    const map = Object.fromEntries([...file.matchAll(/^\s+"([a-z0-9-]+)": "([^"]+)",?$/gm)].map((m) => [m[1], m[2]]));
    for (const s of v.screens) {
      assert.ok("fixture" in s && "link_screen" in s, `${app}/${s.id}`);
      assert.equal(s.fixture === null, !!s.pre_login, `${app}/${s.id} fixture`);
      assert.equal(map[s.id] ?? null, s.link_screen ?? null, `${app}/${s.id} route`);
    }
    assert.equal(Object.keys(map).length, v.screens.filter((s) => s.link_screen).length, app);
  }
});

test("R62: a tip is read (whole or to the cent) and anything else refuses the link", () => {
  assert.equal(parseQaLink(`bhojango://qa/open?screen=bag&tip=20`)?.tip, 20);
  assert.equal(parseQaLink(`bhojango://qa/open?screen=bag&tip=2.50`)?.tip, 2.5);
  assert.equal(parseQaLink(`bhojango://qa/open?screen=bag&tip=-1`), null);
  assert.equal(parseQaLink(`bhojango://qa/open?screen=bag&tip=abc`), null);
});
