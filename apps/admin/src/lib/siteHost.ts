// Spec 03 section 5: which country an admin request's host is (config/markets.json for the image's APP_ENV).
// No Next imports: the proxy and the tests use it.
import { internalCoreUrl, markets, siteFor, type Site } from "@bhojango/ui/sites";

/** The country of an admin host, or null (404). A local build may set NEXT_PUBLIC_CORE_URL / NEXT_PUBLIC_REALTIME_URL. */
export function siteOfHost(host: string | null | undefined, appEnv: string | undefined = process.env.APP_ENV): Site | null {
  return siteFor(markets, appEnv, host, "admin", {
    core: process.env.NEXT_PUBLIC_CORE_URL,
    realtime: process.env.NEXT_PUBLIC_REALTIME_URL,
  });
}

export function requestHost(h: { get(name: string): string | null }): string | null {
  return h.get("x-forwarded-host") ?? h.get("host");
}

const SERVICES = /^\/api\/(user|restaurant|order|payment|realtime)\/(.*)$/;

/**
 * Where the console's /api/... calls go for a country when CORE_INTERNAL_URLS says (QA, production: one image,
 * both countries); null when it is unset (local: next.config.mjs's rewrites, one stack). Realtime has no
 * internal address in the spec: its public one.
 */
export function apiTarget(site: Pick<Site, "code" | "api" | "realtime">, pathname: string, search: string, env: Record<string, string | undefined> = process.env): URL | null {
  const m = SERVICES.exec(pathname);
  if (!m || !env.CORE_INTERNAL_URLS?.trim()) return null;
  const base = m[1] === "realtime" ? site.realtime : internalCoreUrl(site.code, env, site.api);
  return new URL(`${base.replace(/\/+$/, "")}/api/v1/${m[2]}${search}`);
}
