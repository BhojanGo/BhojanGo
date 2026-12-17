// node --test: R19 store ids and the production build guard (plugins/store-config.js),
// and the checked-in config/store.json and apps/*/eas.json.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";

const require = createRequire(import.meta.url);
const { applyStoreConfig, isPlaceholder, loadMarkets, loadStore, productionProblems } = require("../plugins/store-config.js");

const REAL = {
  apple: { teamId: "AB12CD34EF", applePayMerchantId: "merchant.com.example.app" },
  google: { serviceAccountKeyPath: "./secrets/play.json" },
  apps: {
    customer: { easProjectId: "0b6c2f4e-8f1a-4c4e-9a52-3c1f0d2b7e91", iosBundleId: "com.example.app", ascAppId: "1234567890",
      androidPackage: "com.example.app", applePay: true },
  },
};
const PROD_ENV = {
  EAS_BUILD_PROFILE: "production", EXPO_PUBLIC_APP_ENV: "production",
  EXPO_PUBLIC_WEB_URL: "https://www.example.com",
};
const MARKETS = { production: {
  US: { api: "https://api.example.com", realtime: "https://rt.example.com" },
  IN: { api: "https://api.example.in", realtime: "https://rt.example.in" },
} };
const withMarket = (code: string, patch: object) => ({ production: { ...MARKETS.production, [code]: { ...(MARKETS.production as Record<string, object>)[code], ...patch } } });
const BASE = { name: "BhojanGo", ios: { bundleIdentifier: "x" }, android: { package: "x" }, extra: { eas: { projectId: "your-eas-project-id" } },
  plugins: ["expo-router", ["@stripe/stripe-react-native", { enableGooglePay: true }]] };

test("placeholders are recognised", () => {
  for (const v of ["{APPLE_TEAM_ID}", "your-eas-project-id", "", undefined, "REPLACE_ME"]) assert.equal(isPlaceholder(v), true, String(v));
  for (const v of ["AB12CD34EF", "com.bhojango.app", "0b6c2f4e-8f1a-4c4e-9a52-3c1f0d2b7e91"]) assert.equal(isPlaceholder(v), false, v);
});

test("a ready production build gets its ids, encryption answered, the Apple Pay merchant", () => {
  const c = applyStoreConfig(BASE, "customer", { env: PROD_ENV, store: REAL });
  assert.equal(c.ios.bundleIdentifier, "com.example.app");
  assert.equal(c.ios.appleTeamId, "AB12CD34EF");
  assert.equal(c.ios.config.usesNonExemptEncryption, false);
  assert.equal(c.android.package, "com.example.app");
  assert.equal(c.extra.eas.projectId, "0b6c2f4e-8f1a-4c4e-9a52-3c1f0d2b7e91");
  assert.deepEqual(c.plugins[1], ["@stripe/stripe-react-native", { enableGooglePay: true, merchantIdentifier: "merchant.com.example.app" }]);
});

test("a production build stops on a placeholder id, an http or localhost address, or a non-production APP_ENV", () => {
  const run = (over: { env?: object; markets?: object; store?: object } = {}) =>
    applyStoreConfig(BASE, "customer", { env: { ...PROD_ENV, ...over.env }, store: over.store ?? REAL, markets: over.markets ?? MARKETS });
  assert.doesNotThrow(() => run());
  const placeholder = { ...REAL, apple: { ...REAL.apple, applePayMerchantId: "{APPLE_PAY_MERCHANT_ID}" } };
  assert.throws(() => run({ store: placeholder }), /applePayMerchantId is a placeholder/);
  assert.throws(() => run({ env: { EXPO_PUBLIC_WEB_URL: "https://localhost:3000" } }), /this computer/);
  assert.throws(() => run({ env: { EXPO_PUBLIC_APP_ENV: "qa" } }), /not "production"/);
  assert.throws(() => run({ env: { EXPO_PUBLIC_TEST_GET_TIMEOUT_MS: "150000" } }), /TEST_GET_TIMEOUT/);
  assert.throws(() => applyStoreConfig(BASE, "customer", { env: { EXPO_PUBLIC_APP_ENV: "production" }, store: REAL, markets: MARKETS }), /EXPO_PUBLIC_WEB_URL is not set/);
});

test("a production build checks every production address in markets.json, and refuses a local override", () => {
  const run = (markets: object, env: object = {}) => applyStoreConfig(BASE, "customer", { env: { ...PROD_ENV, ...env }, store: REAL, markets });
  // each country, each of api and realtime
  assert.throws(() => run(withMarket("IN", { api: "http://api.example.in" })), /production\.IN\.api must be https/);
  assert.throws(() => run(withMarket("US", { realtime: "https://localhost:8004" })), /production\.US\.realtime points at this computer/);
  assert.throws(() => run(withMarket("IN", { realtime: "https://{REALTIME_HOST}" })), /production\.IN\.realtime is a placeholder/);
  assert.throws(() => run(withMarket("IN", { realtime: undefined })), /production\.IN\.realtime is not set/);
  assert.throws(() => run({ qa: MARKETS.production }), /no "production" countries/);
  // the local override of both countries' servers has no place in a store build
  assert.throws(() => run(MARKETS, { EXPO_PUBLIC_CORE_URL: "https://api.example.com" }), /EXPO_PUBLIC_CORE_URL is set/);
  assert.throws(() => run(MARKETS, { EXPO_PUBLIC_REALTIME_URL: "https://rt.example.com" }), /EXPO_PUBLIC_REALTIME_URL is set/);
});

test("the checked-in config/markets.json passes the production check on its own", () => {
  assert.deepEqual(productionProblems(REAL, "customer", PROD_ENV, loadMarkets()), []);
});

test("other builds take the real ids and skip placeholders without failing", () => {
  const c = applyStoreConfig(BASE, "customer", { env: { EXPO_PUBLIC_APP_ENV: "qa" }, store: loadStore() });
  assert.equal(c.ios.bundleIdentifier, "com.bhojango.app");
  assert.equal(c.extra.eas.projectId, "your-eas-project-id"); // untouched: push skips it quietly
  assert.equal(c.ios.appleTeamId, undefined);
  assert.equal(c.ios.config.usesNonExemptEncryption, false);
  assert.deepEqual(c.plugins[1], ["@stripe/stripe-react-native", { enableGooglePay: true }]);
});

test("the checked-in store file and eas.json: all three apps, production stops until filled in", () => {
  const store = loadStore();
  for (const app of ["customer", "partner", "rider"]) {
    assert.ok(productionProblems(store, app, PROD_ENV).some((p: string) => p.includes("easProjectId")), app);
    const eas = JSON.parse(readFileSync(new URL(`../../../apps/${app}/eas.json`, import.meta.url), "utf8"));
    assert.deepEqual(Object.keys(eas.build).filter((k) => k !== "base"), ["development", "preview", "production"]);
    const prod = eas.build.production.env;
    assert.equal(prod.EXPO_PUBLIC_APP_ENV, "production");
    assert.match(prod.EXPO_PUBLIC_WEB_URL, /^https:\/\//);
    for (const k of ["EXPO_PUBLIC_CORE_URL", "EXPO_PUBLIC_REALTIME_URL"]) assert.equal(prod[k], undefined, `${app} production eas.json has no ${k}: markets.json has the addresses`);
  }
});

test("the Kitchen app's order alert rings in the foreground only: no iOS background audio (Apple 2.5.4)", () => {
  const app = JSON.parse(readFileSync(new URL("../../../apps/partner/app.json", import.meta.url), "utf8"));
  const entry = app.expo.plugins.find((p: unknown) => Array.isArray(p) && p[0] === "expo-audio");
  assert.ok(entry, "expo-audio plugin configured");
  assert.deepEqual(entry[1], { microphonePermission: false, recordAudioAndroid: false, enableBackgroundPlayback: false });
  // The installed plugin still takes that option, and still defaults it to on (so leaving it out adds "audio").
  const plugin = readFileSync(require.resolve("expo-audio/plugin/build/withAudio.js", { paths: [new URL("../../../apps/partner/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")] }), "utf8");
  assert.match(plugin, /enableBackgroundPlayback = true/);
  assert.match(plugin, /UIBackgroundModes\.push\('audio'\)/);
  // No other plugin in the app asks for background modes.
  assert.equal(app.expo.ios.infoPlist?.UIBackgroundModes, undefined);
});
