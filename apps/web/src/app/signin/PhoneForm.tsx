"use client";
// The Phone tab of /signin (WebSignIn): the country's calling code comes from Markets
// (the directory), the code is sent by SMS, then /signin/code.
import { errorMessage } from "@bhojango/api-client";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { phoneExample, phonePlaceholder, reformatPhone, toE164, typePhone } from "@bhojango/i18n";

import { Chevron } from "@/components/Icons";
import { useSession } from "@/lib/client";
import { useT } from "@/lib/i18n";
import { codeSendError } from "./emailAuth";
import { WrongCountryNotice, wrongCountrySite, type WrongSite } from "./WrongCountryNotice";

type Country = { code: string; name: string; phone_code: string };

export function PhoneForm({ countries, initial, next }: { countries: Country[]; initial: string | null; next: string }) {
  const t = useT();
  const router = useRouter();
  const sendCode = useSession((s) => s.sendCode);
  const [code, setCode] = useState(initial);
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wrong, setWrong] = useState<WrongSite | null>(null);
  const inputId = useId();
  const helpId = useId();
  const country = countries.find((c) => c.code === code) ?? null;
  const digits = number.replace(/\D/g, "");
  const ok = !!country && digits.length >= 6 && digits.length <= 15;  // enough to try; R38: send() checks it's a real number

  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!country || !ok) return;
    setBusy(true);
    setError(null);
    setWrong(null);
    const phone = toE164(number, country.code);  // R38: E.164, any country's number when typed with +
    if (!phone) {
      setError(t("common.phone_invalid", { example: phoneExample(country.code) }));
      setBusy(false);
      return;
    }
    try {
      await sendCode(phone, country.code);
      router.push(`/signin/code?${new URLSearchParams({ phone, country: country.code, next })}`);
    } catch (err) {
      const elsewhere = wrongCountrySite(err);
      if (elsewhere) setWrong(elsewhere);
      else setError(codeSendError(err, t, errorMessage((err as { body?: unknown }).body, t("signin.send_failed")), country.code));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={send} noValidate>
      <div className="mt-6">
        <label htmlFor={inputId} className="block text-label">{t("signin.mobile")}</label>
        <span className="mt-2 flex min-h-14 items-center overflow-hidden rounded-[14px] border-2 border-[#0B5D66] text-body-lg focus-within:ring-2 focus-within:ring-[#0B5D66]/30 py-1.5">
          <span className="relative flex h-full shrink-0 items-center gap-[6px] border-r border-[#E2E7E8] px-[14px] font-bold">
            {country && <span className="rounded-[5px] bg-[#111418] px-[5px] py-[2px] text-caption text-white">{country.code}</span>}
            {country?.phone_code}
            {countries.length > 1 && <Chevron color="#3D4A4E" />}
            {countries.length > 1 && (
              <select aria-label={t("signin.country_code")} value={code ?? ""} onChange={(e) => { setCode(e.target.value); setNumber((n) => reformatPhone(n, e.target.value)); }} className="absolute inset-0 cursor-pointer opacity-0">
                {countries.map((c) => (
                  <option key={c.code} value={c.code}>{`${c.name} ${c.phone_code}`}</option>
                ))}
              </select>
            )}
          </span>
          <input
            id={inputId}
            name="phone"
            type="tel"
            inputMode="tel"
            autoComplete="tel-national"
            autoFocus
            aria-describedby={helpId}
            value={number}
            placeholder={phonePlaceholder(country?.code)}
            onChange={(e) => { const v = e.target.value; setNumber((n) => typePhone(n, v, country?.code)); }}
            className="h-full min-w-0 flex-grow bg-transparent px-4 outline-none"
          />
        </span>
        <p id={helpId} className="m-0 mt-[6px] text-small text-muted">{t("signin.help")}{country ? <span data-testid="phone-example" className="block">{t("common.phone_example", { example: phoneExample(country.code) })}</span> : null}</p>
      </div>
      {wrong && <WrongCountryNotice site={wrong} />}
      {error && <p role="alert" className="m-0 mt-3 text-label text-[#8C1D18]">{error}</p>}
      <button type="submit" disabled={!ok || busy} className="mt-5 min-h-14 w-full rounded-full bg-[#0B5D66] px-[22px] text-label text-white hover:bg-[#083F46] disabled:bg-[#8FB3B7] py-1.5">
        {busy ? t("signin.sending") : t("signin.send_code")}
      </button>
    </form>
  );
}
