"use client";
// R86: the offers restaurants pay for themselves, in your scope, with the weekly cap and what this week used.
// Read only: pausing one is done on its rule above (it tells the restaurant why).
import { useQuery } from "@tanstack/react-query";

import { adminApi } from "@/lib/api";
import { apiMessage, money } from "@/lib/ops";

interface RestaurantOffer {
  restaurant_id: string; restaurant_name: string; city: string; currency: string; name: string; template: string;
  live: boolean; paused: boolean; weekly_cap: string | null; used_this_week: string; orders_this_week: number;
}

export function RestaurantOffers({ scope }: { scope: string }) {
  const q = useQuery({
    queryKey: ["ops", "offers", scope],
    queryFn: async () => (await adminApi.get<RestaurantOffer[]>("/user/ops/offers", { params: { scope } })).data,
  });
  return (
    <section aria-label="Restaurant offers" data-testid="restaurant-offers" className="space-y-2 rounded-2xl bg-white p-5">
      <h2 className="m-0 text-h3">Offers restaurants pay for</h2>
      <p className="m-0 text-small text-muted">Running offers that come out of the restaurant&apos;s own payout, with this week&apos;s use of their cap.</p>
      {q.isLoading ? <p aria-busy="true" className="text-small text-muted">Loading offers…</p> : null}
      {q.isError ? <p role="alert" className="text-small">{apiMessage(q.error)}</p> : null}
      {q.data && !q.data.length ? <p className="text-small text-muted">No restaurant is running an offer here.</p> : null}
      {q.data?.length ? (
        <div tabIndex={0} role="region" aria-label="Table" className="table-scroll">
          <table className="table-stack w-full text-left text-small tabular-nums [--stack-inset:0px]">
            <thead className="text-caption text-muted"><tr><th className="py-2">Restaurant</th><th>City</th><th>Offer</th><th>Status</th><th>Weekly cap</th><th>Used this week</th><th>Orders</th></tr></thead>
            <tbody className="divide-y divide-line">
              {q.data.map((o) => (
                <tr key={`${o.restaurant_id}-${o.name}`}>
                  <td className="stack-title py-2 font-bold">{o.restaurant_name}</td><td data-label="City">{o.city}</td><td data-label="Offer">{o.name}</td>
                  <td data-label="Status">{o.paused ? "Paused" : o.live ? "Running" : "Cap used up"}</td>
                  <td data-label="Weekly cap">{o.weekly_cap ? money(o.weekly_cap, o.currency, 2) : "None"}</td>
                  <td data-label="Used this week">{money(o.used_this_week, o.currency, 2)}</td><td data-label="Orders">{o.orders_this_week}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
