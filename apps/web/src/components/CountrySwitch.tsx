"use client";
// The header's US / IN switch. Choosing the other country remembers it in a cookie (so the US host's
// location redirect stops second-guessing the visitor) and goes to that country's web host.
import { usePathname, useSearchParams } from "next/navigation";

import { countryCookieText, switchPath, type CountryCode } from "@/lib/countryRoute";
import { useT } from "@/lib/i18n";

export interface CountrySwitchProps {
  current: CountryCode;
  sites: { code: CountryCode; label: string; web: string }[]; // both countries, from config/markets.json
  cookie: { name: string; domain: string | null };
}

function remember(name: string, code: CountryCode, domain: string | null) {
  document.cookie = countryCookieText(name, code, domain, window.location.protocol === "https:");
}

/** A link to the other country's site that remembers the choice first (the footer's "BhojanGo ..." link). */
export function CountryLink({ code, href, cookie, className, children }: { code: CountryCode; href: string; cookie: CountrySwitchProps["cookie"]; className?: string; children: React.ReactNode }) {
  return (
    <a href={href} data-testid={`country-link-${code}`} className={className} onClick={() => remember(cookie.name, code, cookie.domain)}>
      {children}
    </a>
  );
}

export function CountrySwitch({ current, sites, cookie }: CountrySwitchProps) {
  const t = useT();
  const pathname = usePathname() ?? "/";
  const search = useSearchParams()?.toString();
  return (
    <div role="group" aria-label="US / IN" data-testid="country-switch" className="flex h-9 shrink-0 items-center rounded-full border border-[#E2E7E8] bg-white p-[2px] text-label md:h-10">
      {sites.map((s) => {
        const on = s.code === current;
        const keep = switchPath(pathname);
        const href = on ? undefined : `${s.web.replace(/\/+$/, "")}${keep}${keep === pathname && search ? `?${search}` : ""}`;
        return (
          <a key={s.code} href={href} role={on ? undefined : "link"} aria-current={on ? "true" : undefined}
            aria-label={t("other_site.go", { country: s.label })} data-testid={`country-${s.code}`}
            onClick={on ? undefined : () => remember(cookie.name, s.code, cookie.domain)}
            className={`inline-flex min-h-8 min-w-9 items-center justify-center rounded-full px-2 font-bold md:min-h-9 ${on ? "bg-[#0B5D66] text-white" : "text-[#111418]"}`}>
            {s.code}
          </a>
        );
      })}
    </div>
  );
}
