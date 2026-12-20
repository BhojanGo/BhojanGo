// Next 16 proxy (was middleware), for every page:
// - sends a visitor from India on the US host to the India host (lib/countryRoute.ts);
// - passes the page's path to server components, so a first-time visitor on /{country}/...
//   gets that country in the header (country, currency and languages) before anything else
//   is known about them;
// - R22 security review (S9): a fresh nonce for the page and the Content-Security-Policy that
//   only lets scripts carrying it run (no 'unsafe-inline'). Next reads the nonce from the
//   request's CSP header and puts it on its own scripts; the pages are rendered per request
//   (the root layout reads the request), so every page gets its own.
import { contentSecurityPolicy, newNonce } from "@bhojango/ui/security-headers";
import { NextResponse, type NextRequest } from "next/server";

import { countryCookieName, countryRedirect } from "@/lib/countryRoute";
import { webCsp } from "@/lib/csp";
import { requestHost, siteOfHost } from "@/lib/siteHost";

export function proxy(request: NextRequest) {
  // Spec 03 section 5: the host picks the country; a host that is not in config/markets.json is a 404.
  const site = siteOfHost(requestHost(request.headers));
  if (!site) return new NextResponse("Not found", { status: 404, headers: { "content-type": "text/plain; charset=utf-8" } });
  // Customers only use the US host: a visitor from India goes on to the India host of this environment.
  const indiaWeb = site.others.find((o) => o.code === "IN")?.web;
  const host = requestHost(request.headers)?.toLowerCase() ?? "";
  const to = indiaWeb && new URL(indiaWeb).host !== host
    ? countryRedirect({
        siteCode: site.code,
        method: request.method,
        pathname: request.nextUrl.pathname,
        search: request.nextUrl.search,
        userAgent: request.headers.get("user-agent"),
        cookie: request.cookies.get(countryCookieName(site.env))?.value,
        ip: request.headers.get("x-real-ip"), // set by Caddy from the remote address, replacing anything the client sent
        acceptLanguage: request.headers.get("accept-language"),
        indiaWeb,
      })
    : null;
  if (to) {
    return new NextResponse(null, {
      status: 302,
      headers: { location: to, "cache-control": "private, no-store", vary: "Cookie, Accept-Language" },
    });
  }
  const nonce = newNonce();
  const csp = contentSecurityPolicy(webCsp(site), nonce);
  const headers = new Headers(request.headers);
  headers.set("x-bg-path", request.nextUrl.pathname);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  // pages only: not Next's assets, the food photos, icons or the sitemap/robots files
  matcher: ["/((?!_next/|food/|favicon|icon|apple-icon|robots.txt|sitemap.xml).*)"],
};
