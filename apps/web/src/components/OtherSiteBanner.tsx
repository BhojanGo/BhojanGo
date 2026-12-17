"use client";
// Spec 03 section 5: when GeoIP (GET /markets/hint, asked from the browser so it's the visitor's IP) says the
// visitor is in the other country, a dismissible banner suggests that country's site. A suggestion only:
// GeoIP never refuses anyone (travellers exist). The dismissal is kept for the browser session.
import { useEffect, useState } from "react";

import { urls } from "@/lib/client";
import { useT } from "@/lib/i18n";

export interface OtherSite {
  code: string;
  label: string;
  web: string;
}

const HINT_CACHE = "bg_hint_v2"; // shared with HintRow
const DISMISSED = "bg_other_site_dismissed";

/** The other country the hint puts the visitor in, or null. */
export function hintedSite(country: string | null | undefined, others: OtherSite[]): OtherSite | null {
  return country ? (others.find((o) => o.code === country.toUpperCase()) ?? null) : null;
}

export function OtherSiteBanner({ others }: { others: OtherSite[] }) {
  const t = useT();
  const [site, setSite] = useState<OtherSite | null>(null);

  useEffect(() => {
    let live = true;
    try {
      if (sessionStorage.getItem(DISMISSED)) return;
    } catch {
      /* private mode: show it again next time */
    }
    const show = (h: { country?: string | null } | null) => live && setSite(hintedSite(h?.country, others));
    let cached: { country?: string | null } | null = null;
    try {
      cached = JSON.parse(sessionStorage.getItem(HINT_CACHE) ?? "null");
    } catch {
      /* none */
    }
    if (cached) {
      show(cached);
      return () => {
        live = false;
      };
    }
    fetch(`${urls.core}/api/v1/markets/hint`)
      .then((r) => (r.ok ? r.json() : null))
      .then((h) => {
        if (!h) return;
        try {
          sessionStorage.setItem(HINT_CACHE, JSON.stringify(h));
        } catch {
          /* private mode */
        }
        show(h);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [others]);

  if (!site) return null;
  const dismiss = () => {
    try {
      sessionStorage.setItem(DISMISSED, "1");
    } catch {
      /* private mode */
    }
    setSite(null);
  };
  return (
    <section aria-label={t("other_site.go", { country: site.label })}>
      <div role="status" data-testid="other-site-banner"
        className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 border-b border-[#0B5D66] bg-[#DDEBEC] px-4 py-2 text-label text-[#111418] print:hidden">
        <span>{t("other_site.banner", { country: site.label })}</span>
        <a href={site.web} data-testid="other-site-banner-link" className="inline-flex min-h-11 items-center font-bold text-[#0B5D66] underline">
          {t("other_site.go", { country: site.label })}
        </a>
        <button type="button" onClick={dismiss} data-testid="other-site-banner-dismiss" className="inline-flex min-h-11 items-center font-bold text-[#3D4A4E]">
          {t("other_site.dismiss")}
        </button>
      </div>
    </section>
  );
}
