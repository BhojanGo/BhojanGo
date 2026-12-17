// Spec 03 section 5: one web image and one admin image serve both countries, and the request's host decides
// which. A host is looked up in config/markets.json for the image's APP_ENV ("qa.bhojango.in" is India).
// Pure: the apps read the file and the environment and pass them in (test/sites.test.js).

// A copy of config/markets.json (the single source): the web and admin images are built from the packages their app
// depends on, which leaves config/ out. test/sites.test.js fails when the two differ.
const markets = require("./markets.json");

/** @typedef {{ name: string, phone_code: string, currency: string, web: string, admin: string, api: string, realtime: string }} Market */
/** @typedef {Record<string, Record<string, Market>>} Markets */

/** production names -> "production", "qa" -> "qa", anything else -> "local". */
function marketsKey(appEnv) {
  const v = String(appEnv ?? "").trim().toLowerCase();
  if (v === "production" || v === "prod") return "production";
  return v === "qa" ? "qa" : "local";
}

/** "BhojanGo USA", "BhojanGo India": the name a country goes by in the other country's footer. */
function countryLabel(code, name) {
  return code === "US" ? "USA" : name;
}

/** The host of a Host / X-Forwarded-Host header value: lower case, the first of a list, no spaces. */
function cleanHost(value) {
  return String(value ?? "").split(",")[0].trim().toLowerCase();
}

const hostOf = (url) => new URL(url).host.toLowerCase();

/**
 * The country whose site this host is, or null (the caller answers 404).
 * `which` is "web" or "admin". A local environment (development, test, local) serves any host as its first
 * country: localhost, 127.0.0.1, a container name; US and India both point at the same localhost there.
 * A local build may override both countries' servers (NEXT_PUBLIC_CORE_URL / NEXT_PUBLIC_REALTIME_URL).
 * @param {Markets} markets
 * @param {string | undefined} appEnv
 * @param {string | null | undefined} host
 * @param {"web" | "admin"} [which]
 * @param {{ core?: string, realtime?: string }} [override]
 */
function siteFor(markets, appEnv, host, which = "web", override = {}) {
  const env = marketsKey(appEnv);
  const section = markets[env];
  if (!section) return null;
  const codes = Object.keys(section);
  const h = cleanHost(host);
  const code = codes.find((c) => hostOf(section[c][which]) === h) ?? (env === "local" ? codes[0] : undefined);
  if (!code) return null;
  const local = env === "local";
  const own = section[code];
  const others = codes.filter((c) => c !== code).map((c) => ({
    code: c, name: section[c].name, label: countryLabel(c, section[c].name), web: section[c].web, admin: section[c].admin,
  }));
  return {
    env, code, ...own,
    api: local && override.core ? override.core : own.api,
    realtime: local && override.realtime ? override.realtime : own.realtime,
    label: countryLabel(code, own.name),
    others,
  };
}

/** The addresses the browser may call from this site (the CSP's connect-src): this country's api and realtime, nothing else. */
function connectFor(site) {
  return [site.api, site.realtime];
}

/**
 * Where the server calls core-api for a country: CORE_INTERNAL_URLS (a JSON map country -> address, QA has both
 * countries, production only its own), else the one internal address (CORE_API_INTERNAL_URL, CORE_API_URL; local),
 * else the public api address.
 * @param {string} code
 * @param {Record<string, string | undefined>} env
 * @param {string} publicApi
 */
function internalCoreUrl(code, env, publicApi) {
  const raw = env.CORE_INTERNAL_URLS;
  if (raw && raw.trim()) {
    let map = {};
    try {
      map = JSON.parse(raw);
    } catch {
      throw new Error("CORE_INTERNAL_URLS is not JSON ({\"US\": \"http://...\", \"IN\": \"http://...\"})");
    }
    return map[code] || publicApi;
  }
  return env.CORE_API_INTERNAL_URL || env.CORE_API_URL || publicApi;
}

module.exports = { markets, cleanHost, connectFor, countryLabel, internalCoreUrl, marketsKey, siteFor };
