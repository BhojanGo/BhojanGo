// Spec 03 section 5, server side: the country of the request being served, and where its core-api is.
import { internalCoreUrl, type Site } from "@bhojango/ui/sites";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { cache } from "react";

import { hreflangFor } from "./countryRoute.ts";
import { requestHost, siteOfHost } from "./siteHost";

/** The country this request's host belongs to; an unknown host is a 404 (the proxy already answers it). */
export const currentSite = cache(async (): Promise<Site> => {
  const site = siteOfHost(requestHost(await headers()));
  if (!site) notFound();
  return site;
});

/** core-api's address for server-side calls, for this request's country (CORE_INTERNAL_URLS, else CORE_API_URL for local). */
export async function coreBase(): Promise<string> {
  const site = await currentSite();
  return internalCoreUrl(site.code, process.env, site.api);
}

/**
 * This site's own address (canonical links, the sitemap, robots.txt): the request's country's `web` address.
 * A local environment keeps NEXT_PUBLIC_APP_URL (the local stack's tests and `make dev` expect it).
 */
export async function siteUrl(): Promise<string> {
  const site = await currentSite();
  if (site.env === "local" && process.env.NEXT_PUBLIC_APP_URL) return process.env.NEXT_PUBLIC_APP_URL.replace(/\/+$/, "");
  return site.web.replace(/\/+$/, "");
}

/**
 * Metadata `alternates` for a page path: canonical is this host + path; hreflang says en-US is the US host,
 * en-IN the India host, x-default the US host (search engines see both hosts, the bots are never redirected).
 */
export async function pageAlternates(path: string): Promise<{ canonical: string; languages: Record<string, string> }> {
  const site = await currentSite();
  const own = await siteUrl();
  const web = (code: string) => (site.code === code ? own : site.others.find((o) => o.code === code)?.web ?? own);
  return { canonical: `${own}${path}`, languages: hreflangFor(web("US"), web("IN"), path) };
}
