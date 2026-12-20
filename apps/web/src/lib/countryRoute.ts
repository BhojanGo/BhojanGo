// Customers only use the US web host; a visitor from IN is sent on to the IN host of the same environment.
// Pure (no Next imports): proxy.ts, the header switch and the tests use it. Hosts come from config/markets.json
// through siteOfHost / the Site's `others`, never typed here.
//
// Which country (first match wins): 1. the country cookie (the header switch sets it); 2. the visitor's IP
// (X-Real-IP, set by Caddy) in IN; 3. a browser language with region IN (en-IN, hi-IN, te-IN...); 4. US.
import { isInIp } from "./geo/ip.ts";

export type CountryCode = "US" | "IN";

/** One cookie per environment: QA and production share the parent domain and must not share the choice. */
export function countryCookieName(env: string): string {
  return env === "production" ? "bg_country" : env === "qa" ? "bg_country_qa" : "bg_country_local";
}

export function parseCountryCookie(value: string | null | undefined): CountryCode | null {
  const v = (value ?? "").trim().toUpperCase();
  return v === "US" || v === "IN" ? v : null;
}

/** True when any language in an Accept-Language header carries the region IN (en-IN, hi-IN, te-IN). */
export function localeIsIn(acceptLanguage: string | null | undefined): boolean {
  return (acceptLanguage ?? "").split(",").some((part) => {
    const tag = part.split(";")[0]!.trim();
    return /^[a-z]{2,3}(-[a-z]{4})?-in$/i.test(tag);
  });
}

export function decideCountry(input: { cookie?: string | null; ip?: string | null; acceptLanguage?: string | null }): CountryCode {
  const c = parseCountryCookie(input.cookie);
  if (c) return c;
  if (isInIp(input.ip)) return "IN";
  if (localeIsIn(input.acceptLanguage)) return "IN";
  return "US";
}

const BOT = /bot|crawl|spider|slurp|bingpreview|facebookexternalhit|embedly|quora link|whatsapp|telegram|preview|lighthouse|headless|curl\/|wget\/|python-requests|go-http-client/i;

export function isBot(userAgent: string | null | undefined): boolean {
  return BOT.test(userAgent ?? "");
}

/**
 * Paths that never redirect: well-known files (app links, security.txt, ACME), robots and sitemap, assets.
 * The mobile apps use the custom scheme bhojango:// and call the api hosts, so they have no web path to protect;
 * /.well-known stays put in case universal / app links are added.
 */
export function isStayPath(pathname: string): boolean {
  return (
    pathname.startsWith("/.well-known/") ||
    pathname === "/robots.txt" ||
    pathname === "/sitemap.xml" ||
    pathname.startsWith("/_next/") ||
    pathname.startsWith("/food/") ||
    pathname.startsWith("/api/") ||
    /\.(?:png|jpe?g|gif|webp|avif|svg|ico|css|js|map|txt|xml|json|woff2?|ttf)$/i.test(pathname)
  );
}

/**
 * The address to send the request to, or null (serve here): only a GET/HEAD page request on the US host,
 * not from a bot, and only when the visitor's country is IN. The IN host never redirects, so no loops.
 */
export function countryRedirect(input: {
  siteCode: string;
  method: string;
  pathname: string;
  search: string;
  userAgent?: string | null;
  cookie?: string | null;
  ip?: string | null;
  acceptLanguage?: string | null;
  inWeb: string | undefined;
}): string | null {
  if (input.siteCode !== "US" || !input.inWeb) return null;
  if (input.method !== "GET" && input.method !== "HEAD") return null;
  if (isStayPath(input.pathname) || isBot(input.userAgent)) return null;
  if (decideCountry(input) !== "IN") return null;
  return `${input.inWeb.replace(/\/+$/, "")}${input.pathname}${input.search}`;
}

/** The parent domain two hosts share ("qa.bhojango.com" + "qa.in.bhojango.com" -> "bhojango.com"), or null (localhost). */
export function sharedDomain(hostA: string, hostB: string): string | null {
  const a = hostA.split(":")[0]!.toLowerCase().split(".").reverse();
  const b = hostB.split(":")[0]!.toLowerCase().split(".").reverse();
  const common: string[] = [];
  for (let i = 0; i < Math.min(a.length, b.length) && a[i] === b[i]; i++) common.push(a[i]!);
  return common.length >= 2 ? common.reverse().join(".") : null;
}

/** The Set-Cookie / document.cookie text: 1 year, Lax, Secure on https, Domain only when the hosts share one. */
export function countryCookieText(name: string, code: CountryCode, domain: string | null, secure: boolean): string {
  return `${name}=${code}; Path=/; Max-Age=31536000; SameSite=Lax${domain ? `; Domain=.${domain}` : ""}${secure ? "; Secure" : ""}`;
}

/** hreflang alternates for a page path: en-US -> US host, en-IN -> IN host, x-default -> US host. */
export function hreflangFor(usWeb: string, inWeb: string, path: string): Record<string, string> {
  const at = (web: string) => `${web.replace(/\/+$/, "")}${path}`;
  return { "en-US": at(usWeb), "en-IN": at(inWeb), "x-default": at(usWeb) };
}

/** Where the header switch lands on the other country's site: the same page when it exists in both countries, else the home page. */
export function switchPath(pathname: string): string {
  return /^\/(?:cities|partner|deliver|terms|privacy|help|credits)(?:\/|$)/.test(pathname) ? pathname : "/";
}

/** The country cookie's name and Domain for a site: its own host and its other country's host share the parent domain. */
export function countryCookie(site: { env: string; web: string; others: { web: string }[] }): { name: string; domain: string | null } {
  const other = site.others[0]?.web ?? site.web;
  return { name: countryCookieName(site.env), domain: sharedDomain(new URL(site.web).host, new URL(other).host) };
}
