// R19: the EAS project id push tokens are issued for. Pure (test/push.test.ts).
// config/store.json holds named placeholders until the real ids exist; a build with a
// placeholder simply doesn't register for push (no error, no prompt).

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The EAS project id when it is a real one (a UUID), else null (placeholder, missing). */
export function easProjectId(value: unknown): string | null {
  return typeof value === "string" && UUID.test(value.trim()) ? value.trim() : null;
}

/** What the API calls this phone's platform. */
export function pushPlatform(os: string): "ios" | "android" | null {
  return os === "ios" ? "ios" : os === "android" ? "android" : null;
}

/**
 * R59: which push service a phone registers with. Android: the phone's own FCM token (Firebase, via the
 * app's google-services.json), so no Expo project or Expo relay is needed. iOS: Expo's token, needing a real
 * EAS project id (a placeholder: no push, quietly).
 */
export function pushRoute(platform: "ios" | "android" | null, projectId: unknown):
  { provider: "fcm" } | { provider: "expo"; projectId: string } | null {
  if (platform === "android") return { provider: "fcm" };
  const id = easProjectId(projectId);
  return platform === "ios" && id ? { provider: "expo", projectId: id } : null;
}

/** R70 (Play build on a Samsung): notifications allowed in Settings while the app was still running never reached push,
 * because registering ran only at sign-in and cold start. Back on screen with no token registered yet: try again (quietly,
 * no prompt; still nothing while notifications are off). */
export function registerOnResume(appState: string, registeredToken: string | null): boolean {
  return appState === "active" && !registeredToken;
}
