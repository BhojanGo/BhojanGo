// R58 (part C): a delivery in progress is never lost from the app. The realtime service keeps who is "busy" in memory; if it
// forgets (a restart, a reconnect to an empty store) a rider who killed and reopened the app mid-delivery saw "You're offline"
// and no way back to the order they were carrying. The orders service still knows (GET /orders/driver/active), so the Drive tab
// asks it whenever realtime does not say "busy", and reopens that delivery.

export interface ActiveOrder {
  id?: string | null;
  status?: string | null;
}

/** The order to reopen, or null: one the rider is carrying (ready or picked up) that this phone has not finished or already opened. */
export function resumeTarget(
  liveStatus: string,
  active: ActiveOrder | null | undefined,
  finished: readonly string[],
  opened: string | null,
): string | null {
  if (liveStatus === "busy" || !active?.id) return null; // the busy path opens it
  if (!["ready", "picked_up"].includes(String(active.status ?? ""))) return null;
  if (finished.includes(active.id) || opened === active.id) return null;
  return active.id;
}
