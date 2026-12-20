// node --test: customers only use the US web host; a visitor from India is sent to the India host of the same
// environment. Hosts come from config/markets.json, never typed here.
import assert from "node:assert/strict";
import test from "node:test";

import {
  countryCookieName, countryCookieText, countryRedirect, decideCountry, hreflangFor, isBot, isStayPath, localeIsIndia,
  parseCountryCookie, sharedDomain, switchPath,
} from "../src/lib/countryRoute.ts";
import { ipv6Hi64, isIndiaIp } from "../src/lib/geo/ip.ts";
import { siteOfHost } from "../src/lib/siteHost.ts";
import { markets } from "@bhojango/ui/sites";

const IN_IP = "1.6.0.1"; // the first block APNIC lists for India
const US_IP = "8.8.8.8"; // Google
const web = (env: "qa" | "production", code: "US" | "IN") => markets[env][code].web;
const host = (env: "qa" | "production", code: "US" | "IN") => new URL(web(env, code)).host;

function go(env: "qa" | "production", over: Partial<Parameters<typeof countryRedirect>[0]> = {}) {
  const site = siteOfHost(host(env, "US"), env)!;
  return countryRedirect({
    siteCode: site.code, method: "GET", pathname: "/cities", search: "?q=dosa", indiaWeb: web(env, "IN"),
    userAgent: "Mozilla/5.0 (iPhone)", ...over,
  });
}

for (const env of ["qa", "production"] as const) {
  test(`${env}: an India IP on the US host goes to the India host, same path and query`, () => {
    assert.equal(go(env, { ip: IN_IP }), `${web(env, "IN")}/cities?q=dosa`);
  });
  test(`${env}: a US IP stays; an unknown or missing IP defaults to US`, () => {
    assert.equal(go(env, { ip: US_IP }), null);
    assert.equal(go(env, { ip: "not-an-ip" }), null);
    assert.equal(go(env, { ip: null }), null);
    assert.equal(go(env, {}), null);
  });
  test(`${env}: the India host never redirects`, () => {
    const site = siteOfHost(host(env, "IN"), env)!;
    assert.equal(site.code, "IN");
    assert.equal(go(env, { siteCode: site.code, ip: IN_IP }), null);
    assert.equal(go(env, { siteCode: site.code, ip: US_IP, cookie: "US" }), null);
  });
}

test("the browser language is the fallback when the IP says nothing", () => {
  assert.equal(decideCountry({ acceptLanguage: "en-IN,en;q=0.9" }), "IN");
  assert.equal(decideCountry({ acceptLanguage: "hi-IN" }), "IN");
  assert.equal(decideCountry({ acceptLanguage: "te-IN;q=0.8, en;q=0.5" }), "IN");
  assert.equal(decideCountry({ acceptLanguage: "en-US,en;q=0.9,hi;q=0.5" }), "US");
  assert.equal(decideCountry({ acceptLanguage: "en" }), "US");
  assert.equal(localeIsIndia("sr-Latn-IN"), true);
  assert.equal(localeIsIndia("en-GB"), false);
  assert.equal(decideCountry({ ip: US_IP, acceptLanguage: "en-IN" }), "IN"); // no IP verdict of India: locale decides
});

test("the cookie wins over the IP and the language", () => {
  assert.equal(decideCountry({ cookie: "US", ip: IN_IP, acceptLanguage: "en-IN" }), "US");
  assert.equal(decideCountry({ cookie: "IN", ip: US_IP }), "IN");
  assert.equal(decideCountry({ cookie: "xx", ip: IN_IP }), "IN"); // junk is ignored
  assert.equal(parseCountryCookie("in"), "IN");
  assert.equal(go("qa", { ip: IN_IP, cookie: "US" }), null);
  assert.equal(go("qa", { ip: US_IP, cookie: "IN" }), `${web("qa", "IN")}/cities?q=dosa`);
});

test("the header switch sets a per-environment cookie shared by both hosts", () => {
  assert.equal(countryCookieName("production"), "bg_country");
  assert.equal(countryCookieName("qa"), "bg_country_qa");
  for (const env of ["qa", "production"] as const) {
    const domain = sharedDomain(host(env, "US"), host(env, "IN"));
    assert.equal(domain, "bhojango.com");
    const text = countryCookieText(countryCookieName(env), "IN", domain, true);
    assert.match(text, /^bg_country(_qa)?=IN; Path=\/; Max-Age=31536000; SameSite=Lax; Domain=\.bhojango\.com; Secure$/);
  }
  assert.equal(countryCookieText("bg_country_local", "US", sharedDomain("localhost:3000", "localhost:3000"), false), "bg_country_local=US; Path=/; Max-Age=31536000; SameSite=Lax");
  assert.equal(switchPath("/cities"), "/cities");
  assert.equal(switchPath("/us/seattle/some-kitchen"), "/");
  assert.equal(switchPath("/checkout"), "/");
});

test("search bots, other methods, well-known files, assets and the api are never redirected", () => {
  for (const ua of ["Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", "Mozilla/5.0 (compatible; bingbot/2.0)", "DuckDuckBot/1.1", "facebookexternalhit/1.1"]) {
    assert.equal(isBot(ua), true, ua);
    assert.equal(go("production", { ip: IN_IP, userAgent: ua }), null, ua);
  }
  assert.equal(isBot("Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile Safari/537.36"), false);
  assert.equal(go("qa", { ip: IN_IP, method: "POST" }), null);
  assert.notEqual(go("qa", { ip: IN_IP, method: "HEAD" }), null);
  for (const p of ["/.well-known/assetlinks.json", "/.well-known/apple-app-site-association", "/robots.txt", "/sitemap.xml", "/_next/static/a.js", "/food/dosa.webp", "/favicon.ico", "/api/health"]) {
    assert.equal(isStayPath(p), true, p);
    assert.equal(go("qa", { ip: IN_IP, pathname: p }), null, p);
  }
  assert.equal(isStayPath("/us/seattle/kitchen"), false);
});

test("India IP data: known Indian blocks in, US and junk out, IPv6 too", () => {
  for (const ip of ["1.6.0.1", "1.7.255.255", "103.49.124.9", "219.91.231.255", "::ffff:1.6.0.1"]) assert.equal(isIndiaIp(ip), true, ip);
  for (const ip of ["8.8.8.8", "1.1.1.1", "73.162.0.1", "192.168.1.1", "10.0.0.1", "", "999.1.1.1", "garbage", null, undefined]) assert.equal(isIndiaIp(ip as string), false, String(ip));
  assert.equal(isIndiaIp("2001:ca8::1"), true); // an Indian IPv6 /32 (APNIC)
  assert.equal(isIndiaIp("2001:ca8:ffff:1::5"), true);
  assert.equal(isIndiaIp("[2001:ca8::1]"), true);
  assert.equal(isIndiaIp("2606:4700:4700::1111"), false); // Cloudflare
  assert.equal(isIndiaIp("2001:4860:4860::8888"), false); // Google
  assert.equal(ipv6Hi64("2001:db8::1"), "20010db800000000");
  assert.equal(ipv6Hi64("1:2:3"), null);
  assert.equal(go("production", { ip: "2001:ca8::1" }), `${web("production", "IN")}/cities?q=dosa`);
});

test("hreflang: en-US and x-default are the US host, en-IN is the India host", () => {
  for (const env of ["qa", "production"] as const) {
    const h = hreflangFor(web(env, "US"), web(env, "IN"), "/partner");
    assert.deepEqual(h, { "en-US": `${web(env, "US")}/partner`, "en-IN": `${web(env, "IN")}/partner`, "x-default": `${web(env, "US")}/partner` });
  }
  assert.equal(hreflangFor("https://a.example/", "https://b.example", "/")["en-IN"], "https://b.example/");
});
