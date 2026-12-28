// R28: the pure part of lib/location.ts (no native modules), for node --test.

/** How often an online partner's phone sends its position (time-based, even standing still). */
export const SEND_EVERY_MS = 5000;
/** No position reached BhojanGo for this long: "Location lost", and no offers (the server's window too). */
export const LOST_AFTER_MS = 60000;
/**
 * The background task's options version. A task already running from an older build keeps its old
 * options (R27/R28: distanceInterval 10 m sent nothing while standing still), so a different
 * version restarts it.
 */
export const TRACKING_OPTIONS_VERSION = "2";

/** Online, and the last position BhojanGo took is older than LOST_AFTER_MS (or none since going online). */
export function locationLost(online: boolean, lastSentAt: number | null, onlineSince: number | null, now: number): boolean {
  if (!online) return false;
  const since = lastSentAt ?? onlineSince;
  return since != null && now - since > LOST_AFTER_MS;
}

/**
 * R59: a rider who went online on this phone and no longer has location permission (revoked in Settings, or the app
 * restarted without it) must not stay online: the server would show them available while nothing tracks them.
 * `here`: this phone shares the GPS (lib/location.ts trackingHere); `known`: the server's state has arrived.
 */
export function mustGoOffline(serverStatus: string, known: boolean, here: boolean, permissionGranted: boolean): boolean {
  return known && here && !permissionGranted && serverStatus !== "offline" && serverStatus !== "busy";
}

/** R59: raise the notification for an offer once, and only when the app isn't on screen (the offer sheet shows it then). */
export function shouldAlertOffer(orderId: string, lastAlerted: string | null, appState: string): boolean {
  return orderId !== lastAlerted && appState !== "active";
}

/** The tag of the phone's own alert for an offer (the worker's push sets the same tag, but expo-notifications shows a push
 * under its FCM message id, so the tags never meet). */
export const offerTag = (orderId: string) => `offer-${orderId}`;

/** An offer alert on screen: its id, and the order it is for (ours: from the tag; a push: from its data). */
export type OfferAlert = { id: string; orderId?: string | null };

/** R70 (Play build on a Samsung): one offer showed two "New delivery offer" alerts, the push and the phone's own, and they
 * stayed after the offer lapsed. One alert per offer, only while it is open and the app isn't on screen: keep the push when
 * it is there (ours goes, or isn't raised), and clear every offer alert once the offer is gone or the sheet shows it. */
export function offerAlertPlan(orderId: string | null, shown: OfferAlert[], appActive: boolean): { raise: boolean; dismiss: string[] } {
  if (!orderId || appActive) return { raise: false, dismiss: shown.map((n) => n.id) };
  const ours = offerTag(orderId);
  const pushed = shown.some((n) => n.id !== ours && n.orderId === orderId);
  const stale = shown.filter((n) => n.orderId !== orderId || (pushed && n.id === ours)).map((n) => n.id);
  return { raise: !pushed && !shown.some((n) => n.id === ours), dismiss: stale };
}
