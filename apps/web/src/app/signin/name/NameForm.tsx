"use client";
// R54 (the r53 review: a phone sign-up was "BhojanGo customer" everywhere): the customer's first name,
// asked once after the code. Continue saves it (Profile can change it later); Skip isn't asked again.
import { useRouter } from "next/navigation";
import { useId, useState } from "react";

import { authed, useSession } from "@/lib/client";
import { useT } from "@/lib/i18n";

export function NameForm({ next }: { next: string }) {
  const t = useT();
  const router = useRouter();
  const id = useId();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ok = name.trim().length >= 2;

  async function done(save: boolean) {
    setBusy(true);
    setError(null);
    try {
      const me = save
        ? await authed("PATCH", "/api/v1/users/me", { full_name: name.trim().replace(/\s+/g, " ") })
        : await authed("POST", "/api/v1/users/me/skip-name");
      useSession.setState({ user: me as never });
      router.replace(next);
      router.refresh();
    } catch {
      setError(t("signin.name_failed"));
      setBusy(false);
    }
  }

  return (
    <form data-testid="name-form" onSubmit={(e) => { e.preventDefault(); if (ok) void done(true); }} className="mx-auto w-full max-w-[440px]">
      <h1 className="m-0 text-h1">{t("signin.name_title")}</h1>
      <p className="m-0 mt-2 text-body text-muted">{t("signin.name_sub")}</p>
      <label htmlFor={`${id}-name`} className="mt-6 block text-label">{t("signin.name_label")}</label>
      <input id={`${id}-name`} data-testid="first-name" name="given-name" autoComplete="given-name" autoFocus maxLength={80}
        value={name} onChange={(e) => setName(e.target.value)}
        className="mt-2 min-h-14 w-full rounded-[14px] border-[1.5px] border-[#C9D3D4] px-4 text-body outline-none focus:border-2 focus:border-[#0B5D66] py-1.5" />
      {error && <p role="alert" className="m-0 mt-3 text-label text-[#8C1D18]">{error}</p>}
      <button type="submit" data-testid="name-continue" disabled={!ok || busy}
        className="mt-6 min-h-14 w-full rounded-full bg-[#0B5D66] px-[22px] text-label text-white hover:bg-[#083F46] disabled:bg-[#8FB3B7] py-1.5">
        {t("signin.name_continue")}
      </button>
      <button type="button" data-testid="name-skip" disabled={busy} onClick={() => void done(false)}
        className="mt-3 min-h-12 w-full rounded-full text-label text-[#0B5D66] underline-offset-4 hover:underline py-1.5">
        {t("signin.name_skip")}
      </button>
    </form>
  );
}
