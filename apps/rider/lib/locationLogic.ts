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
