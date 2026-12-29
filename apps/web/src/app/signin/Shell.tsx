// The sign-in, sign-up and code pages' frame (R75). One screen at every size, no scrolling: the form centred in a
// narrow column (max-w-form), and on wide screens (from 1024 px) one small brand panel beside it with Home's three facts
// (R76: a pane-wide panel and the h3 size: measured in all 8 languages at 1024 and 1280 px, every line holds 2+ words;
// at h2 Tamil put each word on its own line).
// No photos, no panel on a phone. The page sits under the 107 px header (the test-site banner included), so at
// 1280 x 720 (a 1920 laptop at 150 %) the whole form is on screen.
import Link from "next/link";
import type { ReactNode } from "react";

import { Check } from "@/components/Icons";
import { getContext } from "@/lib/prefs";

export async function Shell({ children }: { children: ReactNode }) {
  const { t } = await getContext();
  return (
    <div data-auth-page className="container-page py-4 md:py-6">
      <div className="mx-auto flex max-w-5xl items-stretch justify-center gap-8 lg:gap-12">
        <aside className="hidden w-pane shrink-0 flex-col justify-center rounded-hero bg-peacock p-8 text-white lg:flex" data-testid="brand-panel">
          <div className="text-balance text-h3">{t("common.tagline")}</div>
          <ul className="m-0 mt-4 flex list-none flex-col gap-3 p-0 text-body text-[#CFE3E5]">
            {(["fact_fees", "fact_menu_price", "fact_tips"] as const).map((k) => (
              <li key={k} className="flex items-start gap-2"><Check color="#8FD3D9" className="mt-1 shrink-0" /> <span className="text-pretty">{t(`signin.${k}`)}</span></li>
            ))}
          </ul>
        </aside>
        <div className="flex min-w-0 w-full max-w-form flex-col justify-center">
          {children}
          <p className="m-0 mt-4 text-small text-muted">
            {t("signin.agree_before")} <Link href="/terms">{t("signin.terms")}</Link> {t("signin.agree_and")} <Link href="/privacy">{t("signin.privacy")}</Link>.
          </p>
        </div>
      </div>
    </div>
  );
}
