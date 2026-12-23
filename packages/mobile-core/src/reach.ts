// R55 (the r54 review): is BhojanGo reachable from this phone? Every API answer says yes; a request that gets no answer
// (no connection, our address not answering, a GET that timed out, or a gateway's 502/503/504) says no. While it's no,
// a slim bar says "You're offline — showing saved info" (ui/offline-bar.tsx) and money actions (Pay, Place order) wait.
// While offline, /health is asked every few seconds so the bar goes away by itself once BhojanGo answers again.
import { create } from "zustand";

interface Reach {
  offline: boolean;
  /** When it went offline (ms), for tests and logs. */
  since: number | null;
  set: (offline: boolean) => void;
}

/** R60: held on by a QA test link (net=offline): every request fails as it would with no connection. Never set in production. */
let forcedOffline = false;
export function forceOffline(on: boolean): void {
  forcedOffline = on;
  useReach.getState().set(on);
}

export const useReach = create<Reach>((set, get) => ({
  offline: false,
  since: null,
  set: (offline) => {
    if (forcedOffline) offline = true; // R60: a QA test link holds the app offline
    if (get().offline === offline) return;
    set({ offline, since: offline ? Date.now() : null });
  },
}));

type Fetch = (input: Request) => Promise<Response>;

/** No answer from BhojanGo (not a refusal): the fetch threw (not a caller's abort), timed out, or a gateway said so. */
export function unreachable(outcome: { status?: number; error?: unknown }): boolean {
  if (outcome.status != null) return outcome.status === 502 || outcome.status === 503 || outcome.status === 504;
  const e = outcome.error as { name?: string } | null | undefined;
  if (e?.name === "RequestTimeoutError") return true; // load.ts timeoutFetch: a GET that hung
  return e?.name !== "AbortError";
}

/** Wraps the API's fetch: every outcome updates useReach (a caller's own abort says nothing either way). */
export function reachFetch(inner: Fetch, onChange: (offline: boolean) => void = (o) => useReach.getState().set(o)): Fetch {
  return async (request: Request) => {
    if (forcedOffline) {
      onChange(true);
      throw new TypeError("Network request failed");
    }
    try {
      const r = await inner(request);
      onChange(unreachable({ status: r.status }));
      return r;
    } catch (error) {
      if ((error as { name?: string } | null)?.name !== "AbortError") onChange(unreachable({ error }));
      throw error;
    }
  };
}

/**
 * While offline, ask `healthUrl` every `everyMs` (a short timeout each), so the app notices on its own that BhojanGo
 * answers again. Returns a stop function.
 */
export function watchReach(healthUrl: string, everyMs = 5000, base: () => (url: string, init?: RequestInit) => Promise<Response> = () => globalThis.fetch): () => void {
  let timer: ReturnType<typeof setInterval> | null = null;
  const probe = async () => {
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const t = setTimeout(() => controller?.abort(), 4000);
    try {
      const r = await base()(healthUrl, controller ? { signal: controller.signal } : undefined);
      useReach.getState().set(unreachable({ status: r.status }));
    } catch {
      useReach.getState().set(true);
    } finally {
      clearTimeout(t);
    }
  };
  const sync = (offline: boolean) => {
    if (offline && !timer) timer = setInterval(() => void probe(), everyMs);
    if (!offline && timer) {
      clearInterval(timer);
      timer = null;
    }
  };
  sync(useReach.getState().offline);
  const unsub = useReach.subscribe((s) => sync(s.offline));
  return () => {
    unsub();
    if (timer) clearInterval(timer);
    timer = null;
  };
}
