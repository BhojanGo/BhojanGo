"use client";
// The account deletion page: the steps in each app (their labels come from the apps' own words), then deleting
// on the web for whoever is signed in, then email for anyone who can't sign in.
import { formatPhone } from "@bhojango/i18n";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { deleteProblemKey, SUPPORT_EMAIL } from "@/lib/accountDelete";
import { authed, useHydrated, useSession } from "@/lib/client";
import { useT } from "@/lib/i18n";

const card = "rounded-3xl border border-line bg-white p-6";

export function DeleteView() {
  const t = useT();
  const hydrated = useHydrated();
  const user = useSession((s) => s.user);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!confirming) return;
    cancelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && setConfirming(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [confirming, busy]);

  async function remove() {
    setBusy(true);
    setProblem(null);
    try {
      await authed("DELETE", "/api/v1/users/me");
      useSession.setState({ signedIn: false, user: null }); // the server already ended every session
      setDone(true);
    } catch (e) {
      const p = deleteProblemKey(e);
      setProblem(t(p.key, p.amount !== undefined ? { amount: p.amount } : undefined));
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }

  const arrow = " → ";
  const apps = [
    { name: t("account.delete_page.app_customer"), path: [t("tabs.account"), t("account.nav.privacy"), t("account.privacy.delete")], body: t("account.privacy.confirm_body") },
    { name: t("account.delete_page.app_kitchen"), path: [t("partner.rail.help"), t("partner.help.account"), t("account.privacy.delete")], body: t("account.delete.kitchen_body") },
    { name: t("account.delete_page.app_delivery"), path: [t("rider.tabs.account"), t("account.privacy.delete")], body: t("account.delete.delivery_body") },
  ];
  const who = user ? (user.phone ? formatPhone(user.phone) : user.email ?? "") : "";

  return (
    <main className="container-page max-w-3xl py-10">
      <h1 className="text-h1">{t("account.delete_page.title")}</h1>
      <p className="mt-3 text-body text-muted">{t("account.delete_page.intro")}</p>

      <section aria-labelledby="in-app" className="mt-8">
        <h2 id="in-app" className="text-h2">{t("account.delete_page.in_app")}</h2>
        <ul className="mt-4 grid gap-4">
          {apps.map((a) => (
            <li key={a.name} className={card} data-testid="delete-app">
              <h3 className="text-h3">{a.name}</h3>
              <p className="mt-2 font-bold">{a.path.join(arrow)}</p>
              <p className="mt-2 text-small text-muted">{a.body}</p>
            </li>
          ))}
        </ul>
      </section>

      <section id="web" aria-labelledby="on-web" className={`${card} mt-8`}>
        <h2 id="on-web" className="text-h2">{t("account.delete_page.web_title")}</h2>
        {done ? (
          <p role="status" className="mt-3 text-body font-bold" data-testid="delete-done">{t("account.delete_page.done")}</p>
        ) : !hydrated ? null : user ? (
          <>
            <p className="mt-3 text-body">{t("account.delete_page.signed_in_as", { who })}</p>
            <button type="button" data-testid="delete-account" onClick={() => setConfirming(true)} disabled={busy}
              className="mt-4 flex min-h-12 items-center rounded-full bg-[#B3261E] px-5 font-bold text-white hover:bg-[#8C1D18] disabled:opacity-60">
              {t("account.privacy.delete")}
            </button>
          </>
        ) : (
          <>
            <p className="mt-3 text-body">{t("account.delete_page.web_body")}</p>
            <Link href="/signin?next=%2Faccount%2Fdelete%23web" data-testid="delete-sign-in"
              className="mt-4 inline-flex min-h-12 items-center rounded-full bg-peacock px-5 font-bold text-white">
              {t("account.delete_page.sign_in")}
            </Link>
          </>
        )}
        {problem && <p role="alert" className="mt-3 text-label text-[#8C1D18]">{problem}</p>}
      </section>

      <section aria-labelledby="by-email" className="mt-8">
        <h2 id="by-email" className="text-h2">{t("account.delete_page.email_title")}</h2>
        <p className="mt-3 text-body">
          {t("account.delete_page.email_body", { email: SUPPORT_EMAIL })}{" "}
          <a className="font-bold text-peacock underline" href={`mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent("Delete my BhojanGo account")}`}>{SUPPORT_EMAIL}</a>
        </p>
      </section>

      {confirming && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div role="alertdialog" aria-modal="true" aria-labelledby="delete-title" className="w-full max-w-form rounded-3xl bg-white p-6">
            <h3 id="delete-title" className="text-h2">{t("account.privacy.confirm_title")}</h3>
            <p className="mt-3 text-body">{t("account.delete_page.confirm_body")}</p>
            <div className="mt-6 flex flex-wrap justify-end gap-3">
              <button ref={cancelRef} type="button" onClick={() => setConfirming(false)} disabled={busy}
                className="min-h-11 rounded-full border border-line px-5 font-bold">{t("app.account.keep")}</button>
              <button type="button" data-testid="confirm-delete" onClick={remove} disabled={busy}
                className="min-h-11 rounded-full bg-[#B3261E] px-5 font-bold text-white disabled:opacity-60">
                {busy ? t("account.privacy.deleting") : t("account.privacy.confirm")}
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
