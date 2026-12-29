// GPS while online. Android runs a foreground service ("You're online"
// notification), so updates keep coming with the screen off or another app on
// top; each fix goes to realtime, which offers nearby orders and shows the
// customer where their rider is. Stops when the rider goes offline.
//
// Only the phone the rider went online on shares its GPS ("tracking here",
// kept in SecureStore). The same rider signed in on a second phone, or the demo
// rider on QA whose position the demo simulator sends, sees the server's state
// without this phone's GPS fighting the other source; "Use this phone's
// location" on the Drive tab takes over deliberately.
//
// R19 (Google Play background location policy): the background task runs only while
// the delivery partner is online (on shift): it starts when they go online, and
// stops when they go offline, sign out or delete the account (stopTracking), or
// when the server says they are offline.
import { api, color, sessionDeployment, urls, useSession } from "@bhojango/mobile-core";
import * as Location from "expo-location";
import * as Notifications from "expo-notifications";
import type { FirebaseRemoteMessage } from "expo-notifications";
import * as SecureStore from "expo-secure-store";
import * as TaskManager from "expo-task-manager";
import { AppState } from "react-native";

import { type OfferAlert, offerAlertPlan, offerTag, shouldAlertOffer, SEND_EVERY_MS, TRACKING_OPTIONS_VERSION } from "./locationLogic";

export const LOCATION_TASK = "bhojango-rider-location";
const TRACKING_HERE = "rider_tracking_here";
const TRACKING_OPTIONS = "rider_tracking_options";

// R28: when BhojanGo last took a position from this phone (the Drive tab's "Location lost").
let lastSent: number | null = null;
export function lastSentAt(): number | null {
  return lastSent;
}

let watcher: Location.LocationSubscription | null = null;

/** The words on Android's "you're online" notification, in the rider's language (set by the Drive tab). */
let notice = { title: "BhojanGo", body: "" };
export function setTrackingNotice(title: string, body: string) {
  notice = { title, body };
}

// R59: an offer reaches a partner whose app is in the background or swiped away. Push needs a Firebase project and an
// Expo project id (not set up yet), but the location service keeps running either way and every fix's answer says whether
// an offer is waiting: then the phone raises a loud notification itself (tap opens the app on the offer).
const OFFER_CHANNEL = "offers";
const OFFER_NOTICE = "rider_offer_notice";
let offerNotice = { title: "BhojanGo", body: "" };
let alertedOffer: string | null = null;
/** The words of the new-offer notification, in the rider's language (kept on the phone for the service when the app is closed). */
export function setOfferNotice(title: string, body: string) {
  offerNotice = { title, body };
  void SecureStore.setItemAsync(OFFER_NOTICE, JSON.stringify(offerNotice)).catch(() => undefined);
}

/** The Android channel for offers and, on Android 13+, the permission (asked when going online; a "no" shows the Drive card). */
export async function prepareOfferAlerts(): Promise<void> {
  await Notifications.setNotificationChannelAsync(OFFER_CHANNEL, {
    // eslint-disable-next-line import/namespace -- exported by expo-notifications; the lint plugin cannot see its enums
    name: "New deliveries", importance: Notifications.AndroidImportance.MAX, vibrationPattern: [0, 400, 200, 400],
  }).catch(() => undefined);
  const p = await Notifications.getPermissionsAsync().catch(() => null);
  if (p && p.status !== "granted" && p.canAskAgain) await Notifications.requestPermissionsAsync().catch(() => undefined);
}

/** Which offer an alert is for, if it is an offer alert at all (ours by tag, a push by its "offers" channel). */
export function offerAlertOrder(n: Notifications.Notification): string | null | undefined {
  const id = n.request.identifier;
  if (id.startsWith("offer-")) return id.slice("offer-".length);
  const remote = (n.request.trigger as { remoteMessage?: FirebaseRemoteMessage } | null)?.remoteMessage;
  return remote?.notification?.channelId === OFFER_CHANNEL ? (remote.data?.order_id ?? null) : undefined;
}

/** The offer alerts on screen now, with the order each one is for. */
async function shownOfferAlerts(): Promise<OfferAlert[]> {
  const shown = await Notifications.getPresentedNotificationsAsync().catch(() => []);
  return shown.flatMap((n) => {
    const orderId = offerAlertOrder(n);
    return orderId === undefined ? [] : [{ id: n.request.identifier, orderId }];
  });
}

// R77 (Moto, Play v5): true at start, so the first fix after the app or its location task starts also clears an offer alert
// an earlier run left behind (an accepted, delivered offer's alert stayed in the tray across restarts).
let offerAlertsUp = true;
/** Every fix: the open offer (or none) decides which offer alerts stay; a new one rings once while the app is away. */
async function syncOfferAlerts(orderId: string | null): Promise<void> {
  if (!orderId && !offerAlertsUp) return; // nothing was shown: no native call on every fix
  offerAlertsUp = !!orderId;
  const active = (AppState.currentState ?? "background") === "active";
  const plan = offerAlertPlan(orderId, await shownOfferAlerts(), active);
  for (const id of plan.dismiss) await Notifications.dismissNotificationAsync(id).catch(() => undefined);
  if (!orderId || !shouldAlertOffer(orderId, alertedOffer, AppState.currentState ?? "background")) return;
  alertedOffer = orderId;
  if (plan.raise) await alertOffer(orderId);
}

async function alertOffer(orderId: string): Promise<void> {
  if (offerNotice.body === "") {
    const saved = await SecureStore.getItemAsync(OFFER_NOTICE).catch(() => null);
    if (saved) offerNotice = JSON.parse(saved) as typeof offerNotice;
  }
  await Notifications.scheduleNotificationAsync({
    identifier: offerTag(orderId),
    content: { title: offerNotice.title, body: offerNotice.body, sound: "default", priority: Notifications.AndroidNotificationPriority.MAX },
    trigger: { channelId: OFFER_CHANNEL },
  }).catch(() => undefined);
}

/** Did the rider go online on this phone (so this phone shares its GPS)? */
export async function trackingHere(): Promise<boolean> {
  return (await SecureStore.getItemAsync(TRACKING_HERE).catch(() => null)) === "1";
}

async function send(lat: number, lng: number, extra: { heading?: number | null; speed?: number | null; accuracy?: number | null }) {
  // The task can run before the session store is hydrated (app in the background).
  const token = useSession.getState().accessToken ?? (await SecureStore.getItemAsync("access_token").catch(() => null));
  if (!token) return;
  const body = JSON.stringify({
    lat, lng,
    heading: extra.heading != null && extra.heading >= 0 ? extra.heading : undefined,
    speed: extra.speed != null && extra.speed >= 0 ? extra.speed : undefined,
    accuracy: extra.accuracy ?? undefined,
  });
  // R61: the session's own server, read from the store when the app isn't running (a background task): before, a task that ran
  // before the session store started posted to the first country's server, so the position of a rider of the second market never arrived.
  const realtime = (await sessionDeployment().catch(() => null))?.realtime ?? urls.realtime;
  const post = (bearer: string) => fetch(`${realtime}/api/v1/delivery/driver/location`, {
    method: "POST",
    headers: { "content-type": "application/json", authorization: `Bearer ${bearer}` },
    body,
  });
  let res = await post(token).catch(() => null);
  // R27 QA: the access token lasts 15 minutes; this raw POST ignored the 401 after that, so a
  // delivery partner online longer stopped sharing their position (no offers, a frozen map for the
  // customer). Refresh once (the shared, time-limited refresh) and send it again.
  if (res?.status === 401) {
    const fresh = await useSession.getState().refresh().catch(() => null);
    if (fresh) res = await post(fresh).catch(() => null);
  }
  if (res?.ok) {
    lastSent = Date.now();
    const answer = (await res.json().catch(() => null)) as { offer_order_id?: string | null } | null;
    await syncOfferAlerts(answer?.offer_order_id ?? null);
  }
}

TaskManager.defineTask<{ locations: Location.LocationObject[] }>(LOCATION_TASK, async ({ data, error }) => {
  if (error || !data?.locations?.length) return;
  const l = data.locations.at(-1);
  if (!l) return;
  await send(l.coords.latitude, l.coords.longitude, l.coords);
});

/** Location while the app is open (asked when going online). */
export async function askForLocation(): Promise<boolean> {
  const fg = await Location.requestForegroundPermissionsAsync();
  return fg.status === "granted";
}

/** R59: is location allowed right now (while using the app at least)? */
export async function hasForegroundLocation(): Promise<boolean> {
  return (await Location.getForegroundPermissionsAsync().catch(() => null))?.status === "granted";
}

export async function hasBackgroundLocation(): Promise<boolean> {
  return (await Location.getBackgroundPermissionsAsync().catch(() => null))?.status === "granted";
}

/** "Allow all the time", asked separately (Android only shows it in Settings), then
 * switch from following in the app to the foreground service. Only ever asked while
 * the delivery partner is online, after the prominent disclosure (lib/disclosure.tsx,
 * R19): never at start-up, sign-in or sign-up. */
export async function askForBackgroundLocation(): Promise<boolean> {
  const bg = await Location.requestBackgroundPermissionsAsync().catch(() => null);
  if (bg?.status !== "granted") return false;
  if (await trackingHere()) {
    // Still on shift here: the background task takes over from following in the app.
    watcher?.remove();
    watcher = null;
    await startTracking();
  }
  return true;
}

export async function currentFix(): Promise<{ lat: number; lng: number } | null> {
  const pos = (await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }).catch(() => null))
    ?? (await Location.getLastKnownPositionAsync().catch(() => null))
    ?? (await firstFix(10000));
  return pos ? { lat: pos.coords.latitude, lng: pos.coords.longitude } : null;
}

/** Right after a cold start the GPS may not have a fix yet: wait briefly for the first one. */
function firstFix(ms: number): Promise<Location.LocationObject | null> {
  return new Promise((resolve) => {
    let sub: Location.LocationSubscription | null = null;
    const done = (v: Location.LocationObject | null) => {
      clearTimeout(timer);
      sub?.remove();
      resolve(v);
    };
    const timer = setTimeout(() => done(null), ms);
    Location.watchPositionAsync({ accuracy: Location.Accuracy.Balanced }, (l) => done(l))
      .then((s) => (sub = s))
      .catch(() => done(null));
  });
}

export async function startTracking(): Promise<void> {
  await SecureStore.setItemAsync(TRACKING_HERE, "1").catch(() => undefined);
  const bg = await Location.getBackgroundPermissionsAsync().catch(() => null);
  if (bg?.status === "granted") {
    // R28: a task started by an older build keeps its old options: restart it with these.
    const started = await Location.hasStartedLocationUpdatesAsync(LOCATION_TASK).catch(() => false);
    const version = await SecureStore.getItemAsync(TRACKING_OPTIONS).catch(() => null);
    if (started && version !== TRACKING_OPTIONS_VERSION) await Location.stopLocationUpdatesAsync(LOCATION_TASK).catch(() => undefined);
    if (!started || version !== TRACKING_OPTIONS_VERSION) {
      await Location.startLocationUpdatesAsync(LOCATION_TASK, {
        accuracy: Location.Accuracy.High,
        // R28: every 5 s even standing still. distanceInterval 10 m sent nothing to a partner waiting
        // for an offer, so their position expired on the server (null) and they got no offers.
        timeInterval: SEND_EVERY_MS,
        distanceInterval: 0,
        deferredUpdatesInterval: 0,
        pausesUpdatesAutomatically: false,
        showsBackgroundLocationIndicator: true,
        foregroundService: {
          notificationTitle: notice.title,
          notificationBody: notice.body,
          notificationColor: color.kesarBright,
          killServiceOnDestroy: false,
        },
      });
      await SecureStore.setItemAsync(TRACKING_OPTIONS, TRACKING_OPTIONS_VERSION).catch(() => undefined);
    }
    return;
  }
  // Only "while using the app": follow the position while the app is open.
  if (!watcher) {
    watcher = await Location.watchPositionAsync({ accuracy: Location.Accuracy.High, timeInterval: SEND_EVERY_MS, distanceInterval: 0 },
      (l) => void send(l.coords.latitude, l.coords.longitude, l.coords));
  }
}

export async function stopTracking(): Promise<void> {
  await SecureStore.deleteItemAsync(TRACKING_HERE).catch(() => undefined);
  await SecureStore.deleteItemAsync(TRACKING_OPTIONS).catch(() => undefined);
  lastSent = null;
  watcher?.remove();
  watcher = null;
  if (await Location.hasStartedLocationUpdatesAsync(LOCATION_TASK).catch(() => false)) {
    await Location.stopLocationUpdatesAsync(LOCATION_TASK);
  }
}

/** One fix now (going online, or a manual refresh). */
export async function sendNow(): Promise<{ lat: number; lng: number } | null> {
  const fix = await currentFix();
  if (fix) await send(fix.lat, fix.lng, {});
  return fix;
}

export { api };
