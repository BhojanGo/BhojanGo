// The signed-in session and the typed API client for the Expo apps (P17). R61: the logic is session-core.ts (the
// session and the server it lives on, tested under node); this file wires it to SecureStore and the app's fetch.
// Tokens and their market live in SecureStore; the client adds the access token, refreshes it once on a 401 (one
// refresh shared by concurrent requests, at the session's own server) and signs out if the refresh token is refused.
import * as SecureStore from "expo-secure-store";

import { bagFollowsSession } from "./bag";
import type { Deployment } from "./deployment";
import { appEnv } from "./env";
import { getTimeoutMs, timeoutFetch } from "./load";
import { reachFetch } from "./reach";
import { deviceLocale } from "./locale";
import { DEPLOYMENTS } from "./markets";
import { AdminAccountError, createSessionCore, type User } from "./session-core";

const env = (k: string, fallback: string) => (process.env as Record<string, string | undefined>)[k] || fallback;

const core = createSessionCore({
  // Spec 03 section 4: one deployment (server) per country (config/markets.json for this build's environment; a local
  // build may override both with EXPO_PUBLIC_CORE_URL / EXPO_PUBLIC_REALTIME_URL). The emulator reaches the host's
  // services through `adb reverse` (see README).
  deployments: DEPLOYMENTS,
  store: {
    getItemAsync: (k) => SecureStore.getItemAsync(k),
    setItemAsync: (k, v) => SecureStore.setItemAsync(k, v),
    deleteItemAsync: (k) => SecureStore.deleteItemAsync(k),
  },
  workerUrl: env("EXPO_PUBLIC_WORKER_URL", "http://localhost:8006"),
  // The app's language (the person's choice, else the phone's): i18n.tsx keeps the choice under this key.
  language: async () => (await SecureStore.getItemAsync("bg.language").catch(() => null)) || deviceLocale() || null,
  // R28: a failed request goes to the device log (logcat "ReactNativeJS") with its X-Request-ID, the
  // id the API logs it under. Never the body, the token or the query (only the path).
  onFailure: (f) => console.info(`[api] ${f.id} ${f.method} ${f.path} ${f.status ?? f.error} ${f.ms}ms`),
  // R9: a GET that hangs fails after 8 s, so a screen shows "Can't reach BhojanGo" and Retry (load.ts).
  // R23: a throwaway-stack build may ask for longer (getTimeoutMs; never production or QA).
  // Written out in full so Expo inlines it.
  // R55: every answer (or none) also tells the app whether BhojanGo is reachable (reach.ts: the offline bar, Pay waits).
  apiFetch: reachFetch(timeoutFetch(getTimeoutMs(appEnv(), process.env.EXPO_PUBLIC_TEST_GET_TIMEOUT_MS))),
});

export const { useSession, api, emailAuth, beforeSignOut, activeCountry, onDeploymentChange, sessionDeployment } = core;
bagFollowsSession(useSession); // R73: signing out empties the bag
export { AdminAccountError };
export type { CountryChoice } from "./session-core";
export type { User };

/** Where this session's servers are now. `core` and `realtime` follow the session's market (read them when you use them). */
export const urls = {
  get core() {
    return core.current().api;
  },
  get realtime() {
    return core.current().realtime;
  },
  worker: env("EXPO_PUBLIC_WORKER_URL", "http://localhost:8006"),
  /** The website (legal pages, the photo library): R19 Account -> Legal in the Kitchen and Delivery apps. */
  web: env("EXPO_PUBLIC_WEB_URL", "http://localhost:3000"),
};

/** The countries this build can sign in to (markets.json), in the file's order. */
export const deployments: readonly Deployment[] = DEPLOYMENTS;

/**
 * A live realtime socket that opens again when it closes, until the returned stop function
 * is called. realtime closes a socket when its token expires (4401, R22 S10): the token is
 * refreshed and the socket reopened at once. A refused socket (4004 not yours, 4403 no longer
 * yours, 4429 too many) isn't reopened; other drops retry with a growing wait.
 *
 * R27 `heartbeatMs` (the kitchen socket): send "ping" that often; a socket that hears nothing
 * (no message, no "pong") for 2.5 heartbeats is treated as dead (a half-open connection never
 * fires onclose) and reopened. `onState` hears when the socket opens and closes.
 */
export function liveSocket(path: string, onMessage: (e: { data?: unknown }) => void,
  options: { heartbeatMs?: number; onState?: (open: boolean) => void } = {}): () => void {
  let stopped = false;
  let ws: WebSocket | null = null;
  let retry: ReturnType<typeof setTimeout> | null = null;
  let beat: ReturnType<typeof setInterval> | null = null;
  let failures = 0;
  let heard = 0;
  const { heartbeatMs, onState } = options;
  const quiet = () => {
    if (beat) clearInterval(beat);
    beat = null;
  };
  const open = () => {
    if (stopped) return;
    // R27: the token goes in the Authorization header (React Native's WebSocket takes headers), never
    // in the URL, where uvicorn's access log and any proxy would keep it.
    const socket = new WebSocket(wsUrl(path), null, { headers: wsHeaders() });
    ws = socket;
    socket.onopen = () => {
      failures = 0;
      heard = Date.now();
      onState?.(true);
      if (heartbeatMs) {
        quiet();
        beat = setInterval(() => {
          if (Date.now() - heard > heartbeatMs * 2.5) {
            quiet();
            socket.close(); // dead without a close: onclose reopens it
            return;
          }
          try {
            socket.send("ping");
          } catch {
            // closing already
          }
        }, heartbeatMs);
      }
    };
    socket.onmessage = (e) => {
      heard = Date.now();
      onMessage(e);
    };
    socket.onclose = (e) => {
      if (ws !== socket) return; // an older socket closing late
      quiet();
      onState?.(false);
      const code = e.code ?? 0;
      if (stopped || [4004, 4403, 4429].includes(code)) return;
      failures += 1;
      const again = (wait: number) => {
        if (!stopped) retry = setTimeout(open, wait);
      };
      if (code === 4401 || code === 4001) {
        void useSession.getState().refresh().catch(() => null).then((t) => again(t ? 0 : Math.min(30000, 2000 * failures)));
      } else {
        again(Math.min(30000, 2000 * failures));
      }
    };
  };
  open();
  return () => {
    stopped = true;
    quiet();
    if (retry) clearTimeout(retry);
    ws?.close();
  };
}

/** The realtime WebSocket URL for a path. No token in it (R27): liveSocket sends wsHeaders(). */
export function wsUrl(path: string): string {
  return `${urls.realtime.replace(/^http/, "ws")}${path}`;
}

/** The realtime WebSocket's sign-in: the access token as an Authorization header (realtime reads it first). */
export function wsHeaders(): Record<string, string> {
  const token = useSession.getState().accessToken;
  return token ? { Authorization: `Bearer ${token}` } : {};
}
