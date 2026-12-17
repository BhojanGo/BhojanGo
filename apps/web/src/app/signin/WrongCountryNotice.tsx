"use client";
// Spec 03 section 5: signing in on the wrong country's site gets 409 wrong_country with that country's site.
// The page says where the account is, with a link to sign in there.
import { ApiError } from "@bhojango/api-client";
import { countryLabel } from "@bhojango/ui/sites";

import { useT } from "@/lib/i18n";

export interface WrongSite {
  label: string;
  href: string;
}

/** Where to go instead: from a failed call (an ApiError) or a raw 409 answer; null for any other error. */
export function wrongCountrySite(err: unknown, raw?: { status: number; body: unknown }): WrongSite | null {
  const status = err instanceof ApiError ? err.status : raw?.status;
  const body = (err instanceof ApiError ? err.body : raw?.body) as
    | { code?: string; country?: string; site?: { name?: string; web?: string }; detail?: { code?: string } }
    | undefined;
  if (status !== 409 || !body || (body.code ?? body.detail?.code) !== "wrong_country" || !body.site?.web) return null;
  return { label: countryLabel(body.country ?? "", body.site.name ?? ""), href: `${body.site.web.replace(/\/+$/, "")}/signin` };
}

export function WrongCountryNotice({ site }: { site: WrongSite }) {
  const t = useT();
  return (
    <p role="alert" data-testid="wrong-country" className="m-0 mt-3 text-label text-[#8C1D18]">
      {t("auth.wrong_country_site", { country: site.label })}{" "}
      <a href={site.href} data-testid="wrong-country-link" className="inline-flex min-h-11 items-center font-bold text-[#0B5D66] underline">
        {t("other_site.footer", { country: site.label })}
      </a>
    </p>
  );
}
