// /signin (WebSignIn, MWebSignIn): Phone and Email as one segmented control, Google below both. R75: sign-in and
// sign-up are two pages that link to each other (/signup). Phone: the code goes to /signin/code. Email: password or an
// email code (EmailForm). ?way=email opens the Email tab. Old links (?mode=create) go on to /signup.
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import { getContext } from "@/lib/prefs";
import { authProviders } from "@/lib/server";
import { EmailForm } from "./EmailForm";
import { GoogleSignIn } from "./GoogleSignIn";
import { safeNext } from "./next";
import { PhoneForm } from "./PhoneForm";
import { Shell } from "./Shell";
import { SignInTabs } from "./SignInTabs";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getContext();
  return { title: t("signin.title"), robots: { index: false, follow: false } };
}

export default async function SignInPage({ searchParams }: { searchParams: Promise<{ next?: string; way?: string; mode?: string }> }) {
  const { next, way, mode } = await searchParams;
  if (mode === "create") redirect(`/signup?${new URLSearchParams({ ...(way ? { way } : {}), ...(next ? { next } : {}) })}`);
  const [{ country, directory, place, t }, providers] = await Promise.all([getContext(), authProviders()]);
  const countries = directory.countries.map((c) => ({ code: c.code, name: c.name, phone_code: c.phone_code }));
  // R54 (the r53 review): the phone's country follows where they were: the page they came from (next=/{country}/…:
  // that country's code), else the site's country (their address, a chosen city, the IP hint, the browser), else Markets' first
  const from = /^\/([a-z]{2})(?:\/|$)/.exec(safeNext(next))?.[1]?.toUpperCase();
  const initial = (from && countries.some((c) => c.code === from) ? from : null) ?? country?.code ?? countries[0]?.code ?? null;
  // Google only when the API has it set up; Apple isn't offered on the web yet.
  const google = providers?.google?.client_id ?? null;
  const to = safeNext(next);
  const signup = `/signup?${new URLSearchParams({ ...(way === "email" ? { way } : {}), ...(to !== "/" ? { next: to } : {}) })}`;
  return (
    <Shell>
      <SignInTabs
        initial={way === "email" ? "email" : "phone"}
        title={t("auth.sign_in")}
        sub={t("signin.sub")}
        phone={
          <>
            <PhoneForm countries={countries} initial={initial} next={to} />
            <p className="m-0 mt-3 text-small text-muted">{t("auth.new_here")} <Link href={signup} className="inline-flex min-h-tap items-center font-bold text-peacock underline-offset-4 hover:underline">{t("auth.create_account")}</Link></p>
          </>
        }
        email={<EmailForm country={initial} next={to} hasPlace={!!place} initialMode="signin" />}
        after={google && <GoogleSignIn clientId={google} country={initial} next={to} hasPlace={!!place} />}
      />
    </Shell>
  );
}
