// The Help centre's server-side reads (see help.ts for the topics, types and links client components use).
import type { CoreSchemas } from "@bhojango/api-client";

import { coreFetch } from "./coreFetch";
import type { HelpArticle, HelpHome, HelpTopicPage } from "./help";
import { coreBase } from "./site";

export type Loaded<T> = { ok: true; data: T } | { ok: false; missing: boolean };

/** A Help read on the server: the data, "missing" (404), or an error (the page says so and offers contact). */
async function load<T>(path: string, where: { country?: string | null; language: string }, extra: Record<string, string> = {}): Promise<Loaded<T>> {
  const qs = new URLSearchParams({ language: where.language, ...extra });
  if (where.country) qs.set("country", where.country);
  const base = await coreBase();
  try {
    // A minute's cache: an article published in the console shows within a minute.
    const r = await coreFetch(`${base}/api/v1/help${path}?${qs}`, { next: { revalidate: 60 } });
    if (r.status === 404) return { ok: false, missing: true };
    if (!r.ok) return { ok: false, missing: false };
    return { ok: true, data: (await r.json()) as T };
  } catch {
    return { ok: false, missing: false };
  }
}

type Where = { country?: string | null; language: string };

export const helpHome = (w: Where) => load<HelpHome>("", w);
export const helpTopic = (topic: string, w: Where) => load<HelpTopicPage>(`/topics/${encodeURIComponent(topic)}`, w);
export const helpArticle = (slug: string, w: Where) => load<HelpArticle>(`/articles/${encodeURIComponent(slug)}`, w);
export const helpSearch = (q: string, w: Where) => load<CoreSchemas["SearchResults"]>("/search", w, { q });
