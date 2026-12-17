// Spec 03 section 5: which country a request's host is (config/markets.json for the image's APP_ENV).
// No Next imports: the proxy, the CSP and the tests use it.
import { markets, siteFor, type Site } from "@bhojango/ui/sites";

/** The site (country) of a request's host, or null: the caller answers 404. A local build may set NEXT_PUBLIC_CORE_URL / NEXT_PUBLIC_REALTIME_URL for both countries. */
export function siteOfHost(host: string | null | undefined, appEnv: string | undefined = process.env.APP_ENV): Site | null {
  return siteFor(markets, appEnv, host, "web", {
    core: process.env.NEXT_PUBLIC_CORE_URL,
    realtime: process.env.NEXT_PUBLIC_REALTIME_URL,
  });
}

/** The host a request was made to (behind a load balancer: X-Forwarded-Host first). */
export function requestHost(h: { get(name: string): string | null }): string | null {
  return h.get("x-forwarded-host") ?? h.get("host");
}
