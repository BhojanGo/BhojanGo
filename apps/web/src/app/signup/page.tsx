// /signup (R75): create an account, on its own page. Phone: the code goes to /signin/code and a new number is an account
// from the first code. Email: an email, a new password, then a 6-digit code (EmailForm, create). Links to /signin both ways.
// ?way=email opens the Email tab.
import type { Metadata } from "next";
import Link from "next/link";

import { getContext } from "@/lib/prefs";
import { authProviders } from "@/lib/server";
import { EmailForm } from "../signin/EmailForm";
import { GoogleSignIn } from "../signin/GoogleSignIn";
import { safeNext } from "../signin/next";
import { PhoneForm } from "../signin/PhoneForm";
import { Shell } from "../signin/Shell";
import { SignInTabs } from "../signin/SignInTabs";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getContext();
  return { title: t("auth.create_heading"), robots: { index: false, follow: false } };
}

export default async function SignUpPage({ searchParams }: { searchParams: Promise<{ next?: string; way?: string }> }) {
  const { next, way } = await searchParams;
  const [{ country, directory, place, t }, providers] = await Promise.all([getContext(), authProviders()]);
  const countries = directory.countries.map((c) => ({ code: c.code, name: c.name, phone_code: c.phone_code }));
  const from = /^\/([a-z]{2})(?:\/|$)/.exec(safeNext(next))?.[1]?.toUpperCase();
  const initial = (from && countries.some((c) => c.code === from) ? from : null) ?? country?.code ?? countries[0]?.code ?? null;
  const google = providers?.google?.client_id ?? null;
  const to = safeNext(next);
  const signin = `/signin?${new URLSearchParams({ ...(way === "email" ? { way } : {}), ...(to !== "/" ? { next: to } : {}) })}`;
  return (
    <Shell>
      <SignInTabs
        initial={way === "email" ? "email" : "phone"}
        title={t("auth.create_heading")}
        sub={t("signin.sub")}
        phone={
          <>
            <PhoneForm countries={countries} initial={initial} next={to} />
            <p className="m-0 mt-3 text-small text-muted">{t("auth.have_account")} <Link href={signin} className="inline-flex min-h-tap items-center font-bold text-peacock underline-offset-4 hover:underline">{t("auth.sign_in")}</Link></p>
          </>
        }
        email={<EmailForm country={initial} next={to} hasPlace={!!place} initialMode="create" />}
        after={google && <GoogleSignIn clientId={google} country={initial} next={to} hasPlace={!!place} />}
      />
    </Shell>
  );
}
