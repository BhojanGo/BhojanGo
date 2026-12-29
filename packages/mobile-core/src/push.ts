// R19: push notifications for every app. After sign-in the app asks once for permission
// (a moment after the first screen, never during sign-in itself), gets this phone's Expo
// push token and registers it with core_api (POST /api/v1/me/devices); the worker then
// pushes order updates to it. Sign-out removes it first, while the session still works.
// Everything here is quiet: denied, no project id yet (a placeholder in config/store.json),
// an emulator without Play services, no network: no token, no error shown.
//
// The app hands in expo-notifications and its EAS project id (each app already depends on
// expo-notifications and expo-constants; this package doesn't, so it needs nothing new).
import * as SecureStore from "expo-secure-store";
import { useEffect } from "react";
import { AppState, Platform } from "react-native";

import { pushPlatform, pushRoute, registerOnResume } from "./push-config";
import { api, beforeSignOut, useSession } from "./session";

/** The parts of expo-notifications this uses (pass the module: `import * as Notifications`). */
export interface PushModule {
  getPermissionsAsync(): Promise<{ status: string }>;
  requestPermissionsAsync(): Promise<{ status: string }>;
  getExpoPushTokenAsync(options: { projectId: string }): Promise<{ data: string }>;
  /** R59: the phone's own FCM token (Android); the worker sends to it with Firebase directly. */
  getDevicePushTokenAsync(): Promise<{ data: string }>;
  setNotificationChannelAsync(id: string, channel: { name: string; importance: number; sound?: string | null; vibrationPattern?: number[]; audioAttributes?: { usage?: number; contentType?: number } }): Promise<unknown>;
  /** Optional: only used to remove an older channel a new one replaces. */
  deleteNotificationChannelAsync?(id: string): Promise<void>;
  AndroidImportance: { HIGH: number; MAX?: number };
}

/**
 * An extra Android notification channel an app pushes to (R27: the Kitchen app's "new_orders",
 * ringing with its own sound). `sound` is a file the app bundles (expo-notifications plugin
 * "sounds"); `max`: the loudest importance (heads-up). A channel's sound is fixed once made.
 */
export interface PushChannel {
  id: string;
  name: string;
  sound?: string;
  max?: boolean;
  vibrationPattern?: number[];
  /** R71: play on the Android alarm stream (loud with the media volume down; Do Not Disturb still applies). */
  alarm?: boolean;
  /** R71: older channel ids this one replaces; deleted on startup. */
  deleteOld?: string[];
}

/** expo-notifications' AndroidAudioUsage.ALARM and AndroidAudioContentType.SONIFICATION. */
export const AUDIO_USAGE_ALARM = 4;
export const AUDIO_CONTENT_SONIFICATION = 4;

const TOKEN = "bg.push_token"; // the token this phone registered (to remove on sign-out)
const ASKED = "bg.push_asked"; // asked once on this install: a "no" is never asked again by us
const AFTER_SIGN_IN_MS = 2500;
const SIGN_OUT_WAIT_MS = 3000;

/**
 * Register this phone for push. `projectId`: the app config's extra.eas.projectId (a
 * placeholder skips quietly). `ask`: may show the system permission prompt (once per install).
 * Returns the token, or null when there is none.
 */
export async function registerPush(n: PushModule, projectId: unknown,
  { ask = true, channels = [] }: { ask?: boolean; channels?: PushChannel[] } = {}): Promise<string | null> {
  try {
    const platform = pushPlatform(Platform.OS);
    const route = pushRoute(platform, projectId);
    if (!platform || !route) return null;
    if (platform === "android") {
      // The worker sends with channelId "orders" (shared/providers/push.py): high importance, sound.
      // No sound key = the phone's default notification sound. ("default" is read as a bundled file name:
      // the same sound, but debug builds then show an error toast that covers the bottom of the screen.)
      await n.setNotificationChannelAsync("orders", { name: "BhojanGo", importance: n.AndroidImportance.HIGH });
      for (const c of channels) {
        for (const old of c.deleteOld ?? []) await n.deleteNotificationChannelAsync?.(old).catch(() => undefined);
        await n.setNotificationChannelAsync(c.id, {
          name: c.name, importance: (c.max ? n.AndroidImportance.MAX : undefined) ?? n.AndroidImportance.HIGH,
          ...(c.sound && c.sound !== "default" ? { sound: c.sound } : {}),
          ...(c.vibrationPattern ? { vibrationPattern: c.vibrationPattern } : {}),
          ...(c.alarm ? { audioAttributes: { usage: AUDIO_USAGE_ALARM, contentType: AUDIO_CONTENT_SONIFICATION } } : {}),
        });
      }
    }
    let { status } = await n.getPermissionsAsync();
    if (status !== "granted") {
      const asked = await SecureStore.getItemAsync(ASKED).catch(() => null);
      if (!ask || asked) return null;
      await SecureStore.setItemAsync(ASKED, "1").catch(() => undefined);
      status = (await n.requestPermissionsAsync()).status;
      if (status !== "granted") return null;
    }
    const token = route.provider === "fcm"
      ? (await n.getDevicePushTokenAsync()).data
      : (await n.getExpoPushTokenAsync({ projectId: route.projectId })).data;
    const r = await api.core.POST("/api/v1/me/devices", { body: { token, platform, provider: route.provider } });
    if (r.error) return null;
    await SecureStore.setItemAsync(TOKEN, token).catch(() => undefined);
    return token;
  } catch {
    return null;
  }
}

/** Stop pushes to this phone for the signed-in person (runs before sign-out ends the session). Quiet. */
export async function unregisterPush(): Promise<void> {
  const token = await SecureStore.getItemAsync(TOKEN).catch(() => null);
  if (!token) return;
  await SecureStore.deleteItemAsync(TOKEN).catch(() => undefined); // first: a refused call can't loop back here
  const removed = api.core.DELETE("/api/v1/me/devices", { params: { query: { token } } }).catch(() => undefined);
  await Promise.race([removed, new Promise<void>((r) => setTimeout(() => r(), SIGN_OUT_WAIT_MS))]); // sign-out never waits long
}

beforeSignOut(unregisterPush);

/**
 * In each app's root layout: registers a moment after sign-in (and on each start, signed in).
 * `usePushRegistration(Notifications, Constants.expoConfig?.extra?.eas?.projectId)`.
 */
export function usePushRegistration(n: PushModule, projectId: unknown, channels?: PushChannel[]): void {
  const status = useSession((s) => s.status);
  const userId = useSession((s) => s.user?.id ?? null);
  const key = JSON.stringify(channels ?? []);
  useEffect(() => {
    if (status !== "signed-in" || !userId) return;
    const channels = JSON.parse(key) as PushChannel[];
    const timer = setTimeout(() => void registerPush(n, projectId, { channels }), AFTER_SIGN_IN_MS);
    const resumed = AppState.addEventListener("change", (state) => {
      void SecureStore.getItemAsync(TOKEN).catch(() => null).then((token) => {
        if (registerOnResume(state, token)) void registerPush(n, projectId, { ask: false, channels });
      });
    });
    return () => { clearTimeout(timer); resumed.remove(); };
  }, [status, userId, n, projectId, key]);
}
