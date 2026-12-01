"use client";

/**
 * R49 (the R48 rehearsal's S15): this week's running amounts for every restaurant and delivery partner, worked
 * out by the payout run's own code (GET /finance/week-so-far). Finance saw a week only once it had ended.
 * "Week so far · not final": orders still to come, refunds and disputes change it until the run.
 */
import { useQuery } from "@tanstack/react-query";

import { adminApi } from "@/lib/api";
import { money } from "@/lib/ops";
import { weekLabel } from "@/lib/weeks";

interface Row { name: string; orders: number; to_pay: string; earned?: string; carried_in?: string; restaurant_id?: string; rider_id?: string }
interface Week { currency: string; week: { start: string; end: string }; final: boolean; restaurants: Row[]; riders: Row[] }

export function WeekSoFar({ country }: { country: string }) {
  const q = useQuery({ queryKey: ["week-so-far", country], enabled: Boolean(country), refetchInterval: 60_000,
    queryFn: async () => (await adminApi.get<Week>("/user/finance/week-so-far", { params: { country } })).data });
  const w = q.data;
  const total = (rows: Row[]) => rows.reduce((n, r) => n + Number(r.to_pay), 0);
  return (
    <section className="space-y-3 rounded-2xl bg-white p-6" aria-label="Week so far" data-testid="week-so-far">
      <div className="flex flex-wrap items-baseline gap-3">
        <h2 className="m-0 text-h3">Week so far</h2>
        <span className="rounded-full bg-kesar-tint px-3 py-1 text-label text-kesar-ink" data-testid="week-so-far-not-final">Not final</span>
        {w ? <span className="text-small text-muted">{weekLabel(w.week.start, w.week.end)} · the payout run&apos;s own sums, up to now</span> : null}
      </div>
      {q.isError ? <p role="alert" className="m-0 text-small text-chili">The week so far didn&apos;t load.</p> : null}
      {w ? (
        <div className="grid gap-4 md:grid-cols-2">
          {([["Restaurants", w.restaurants, "restaurant_id"], ["Delivery partners", w.riders, "rider_id"]] as const).map(([title, rows, key]) => (
            <div key={title}>
              <div className="flex justify-between text-label"><span>{title} · {rows.length}</span><span data-testid={`week-so-far-total-${key}`}>{money(String(total(rows)), w.currency, 2)}</span></div>
              {rows.length ? (
                <table className="mt-2 w-full text-left text-small tabular-nums">
                  <tbody className="divide-y divide-line">
                    {rows.map((r) => (
                      <tr key={r[key] ?? r.name} data-testid="week-so-far-row">
                        <td className="py-1.5">{r.name || "—"} <span className="text-muted">· {r.orders} orders</span></td>
                        <td className="py-1.5 text-right font-semibold">{money(r.to_pay, w.currency, 2)}
                          {r.carried_in && Number(r.carried_in) !== 0 ? <span className="block text-caption text-muted">carried in {money(r.carried_in, w.currency, 2)}</span> : null}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="m-0 mt-2 text-small text-muted">No orders yet this week.</p>}
            </div>
          ))}
        </div>
      ) : null}
    </section>
  );
}
