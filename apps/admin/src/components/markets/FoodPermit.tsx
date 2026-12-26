"use client";

/**
 * R49 (the R48 rehearsal's S13): the "Food permit" switch. Where it is on, a restaurant uploads its health
 * district's food establishment permit before it goes live, an admin approves it, and an expired one pauses
 * the restaurant (catalog/service/permits.py). Set for the country; a state can differ either way. QA's US
 * market had it off and no screen could turn it on.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { apiError, can, type CountrySummary, marketsApi, useAdminMe } from "@/lib/markets";

const SETTING = "food_permit_required";

export function FoodPermit({ country }: { country: CountrySummary }) {
  const { data: me } = useAdminMe();
  const qc = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const on = Boolean(country.settings?.[SETTING]);
  const editable = can(me, "markets.edit", country.code);

  async function save(key: string, run: () => Promise<unknown>, done: string) {
    setBusy(key);
    setMsg(null);
    try {
      await run();
      await qc.invalidateQueries({ queryKey: ["markets"] });
      setMsg({ ok: true, text: done });
    } catch (e) {
      setMsg({ ok: false, text: apiError(e) });
    } finally {
      setBusy(null);
    }
  }

  return (
    <section aria-label="Food permit" data-testid="food-permit-switch" className="space-y-3 rounded-2xl border border-line bg-white p-6">
      <div className="flex flex-wrap items-center gap-3">
        <div className="w-full min-w-0 flex-1 sm:w-auto sm:min-w-60">
          <h2 className="m-0 text-h3">Food permit</h2>
          <p className="m-0 mt-1 text-small text-muted">Restaurants upload their health district&apos;s food establishment permit before they go
            live; an admin approves it, and an expired permit pauses the restaurant. A state can differ from the country.</p>
        </div>
        <button type="button" role="switch" aria-checked={on} aria-label={`Food permit required in ${country.name}`} disabled={!editable || busy !== null}
          data-testid="food-permit-country"
          onClick={() => void save("country", () => marketsApi.updateCountry(country.code, { settings: { [SETTING]: !on } }),
            !on ? `${country.name} now asks for a food permit.` : `${country.name} no longer asks for a food permit.`)}
          className={`py-1 min-h-10 rounded-full px-4 font-bold disabled:opacity-50 ${on ? "bg-peacock text-white" : "border border-line-strong text-ink"}`}>
          {on ? "Required" : "Not required"}
        </button>
      </div>
      {country.regions.length ? (
        <ul className="m-0 list-none space-y-2 p-0">
          {country.regions.map((r) => {
            const own = (r.settings ?? {})[SETTING];
            const value = own === true ? "yes" : own === false ? "no" : "inherit";
            return (
              <li key={r.code} className="flex flex-wrap items-center gap-3 text-small">
                <span className="min-w-0 flex-1 font-semibold sm:min-w-40">{r.name}</span>
                <select aria-label={`Food permit in ${r.name}`} data-testid={`food-permit-${r.code}`} value={value} disabled={!editable || busy !== null}
                  onChange={(e) => {
                    const v = e.target.value === "yes" ? true : e.target.value === "no" ? false : null;
                    void save(r.code, () => marketsApi.updateRegion(r.code, { settings: { [SETTING]: v } }), `${r.name}: saved.`);
                  }}
                  className="min-h-10 rounded-full border border-line px-3 py-1.5">
                  <option value="inherit">Same as {country.name} ({on ? "required" : "not required"})</option>
                  <option value="yes">Required</option>
                  <option value="no">Not required</option>
                </select>
              </li>
            );
          })}
        </ul>
      ) : null}
      {!editable ? <p className="m-0 text-small text-muted">A country manager changes this.</p> : null}
      {msg ? <p role="status" className={`m-0 text-small ${msg.ok ? "text-peacock" : "text-chili"}`}>{msg.text}</p> : null}
    </section>
  );
}
