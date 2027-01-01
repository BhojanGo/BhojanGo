// Today's availability of a kitchen, from core_api (server only: it reads the request's country).
import { coreFetch } from "@/lib/coreFetch";
import { coreBase } from "@/lib/site";

import type { Availability } from "./data";

export async function availability(id: string): Promise<Availability | null> {
  const base = await coreBase();
  try {
    // R86: open, paused or closed right now: never a cached minute
    const r = await coreFetch(`${base}/api/v1/restaurants/${id}/availability`, { next: { revalidate: 0 } });
    return r.ok ? ((await r.json()) as Availability) : null;
  } catch {
    return null;
  }
}
