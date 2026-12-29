// R61: the signed-in session and the server (market: US, IN) it lives on, for the three Expo apps. session.ts wires it to
// SecureStore and the app's fetch; the tests (test/session-market.test.ts) run it with an in-memory store and fake servers.
//
// The rule: a session's tokens belong to the server that issued them, so the market is stored WITH the tokens (sign-in,
// refresh) and every request of a signed-in session goes there. Nothing on the phone (region, time zone, language, GPS,
// the sign-in screen's country) moves a session to the other server. Before R61 the sign-in screen's country choice and the
// session shared one "active server": a QA test link's session of one market on a phone set to the other was moved to the
// phone's server by the sign-in screen mounting during the sign-in, got 401 there and was signed out (run 51289273421, the opposite-device leg).
// Device signals only choose the server while signed out (signin-detect.ts: GPS, SIM, language, then the IP hint).
import { ApiError, createApi, newRequestId, unwrap, type ApiConfig, type CoreSchemas } from "@bhojango/api-client";
import { create, type StoreApi, type UseBoundStore } from "zustand";

import { BOOT_WAIT_MS, bootLog, bootReason } from "./boot";
import { chooseDeployment, withCountryRetry, type Deployment } from "./deployment";
import { FIRST_LOAD_TIMEOUT_MS, RequestTimeoutError } from "./load";
import { REFRESH_TIMEOUT_MS, singleFlight } from "./refresh";

/** SecureStore's three calls (session.ts passes expo-secure-store; the tests a Map). */
export interface SecureKeys {
  getItemAsync(key: string): Promise<string | null>;
  setItemAsync(key: string, value: string): Promise<void>;
  deleteItemAsync(key: string): Promise<void>;
}

export const SESSION_KEYS = {
  access: "access_token",
  refresh: "refresh_token",
  /** R61: the session's market, written with the tokens. */
  market: "session_market",
  /** Before R61: the "active server" when the tokens were stored. Not trusted (it could be the sign-in screen's choice). */
  legacyMarket: "deployment_country",
} as const;

export interface Tokens {
  access_token: string;
  refresh_token: string;
}

export type User = CoreSchemas["UserResponse"];
type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

/**
 * R62: a plain fetch that gives up after `ms` (its request aborted, and failed on time even where a fetch ignores the
 * signal). React Native's Android fetch has no read timeout: the pre-R61 market check at start-up could hang for ever.
 */
export function fetchWithin(f: FetchLike, ms: number = FIRST_LOAD_TIMEOUT_MS): FetchLike {
  return (input, init) => {
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<never>((_, reject) => {
      timer = setTimeout(() => {
        controller?.abort();
        reject(new RequestTimeoutError(ms));
      }, ms);
    });
    return Promise.race([f(input, controller ? { ...init, signal: controller.signal } : init), late]).finally(() => clearTimeout(timer));
  };
}

/** R62: the start-up check took longer than the splash waits (BOOT_WAIT_MS). The session is kept; the check goes on. */
export class BootWaitError extends Error {
  constructor(ms: number) {
    super(`No answer in ${Math.round(ms / 1000)} s at start-up`);
    this.name = "BootWaitError";
  }
}

/** The `country` claim of an access token (core_api puts the account's country there), or null. Read only to route, never trusted for access. */
export function tokenCountry(token: string | null | undefined): string | null {
  const part = String(token ?? "").split(".")[1];
  const decode = (globalThis as { atob?: (s: string) => string }).atob; // Hermes and node have it
  if (!part || typeof decode !== "function") return null;
  try {
    const b64 = part.replace(/-/g, "+").replace(/_/g, "/");
    const claims = JSON.parse(decode(b64 + "=".repeat((4 - (b64.length % 4)) % 4))) as { country?: unknown };
    return typeof claims.country === "string" && /^[A-Za-z]{2}$/.test(claims.country) ? claims.country.toUpperCase() : null;
  } catch {
    return null;
  }
}

/** A refused session (the server knows the token and says no), as opposed to a server that is down or busy. */
const refused = (status: number) => status === 401 || status === 403 || status === 422;

export type RestoredMarket =
  | { code: string; how: "claim" | "probe"; tokens?: Tokens }
  | { unreachable: true; error: unknown }
  | null;

/**
 * A session stored before R61 has no market: decide it once. The token's `country` claim first; else ask each server
 * who the token belongs to (GET /users/me; then the refresh token, whose new tokens come back to be stored), the
 * old stored country first. null only when every server refused the session (it is over anyway); `unreachable` when
 * no server answered (stay signed in and try again later). Never decided from the phone.
 */
export async function restoreMarket(o: {
  list: readonly Deployment[]; access: string; refresh: string | null; legacy: string | null; fetch: FetchLike;
}): Promise<RestoredMarket> {
  const by = (code: string | null) => (code ? o.list.find((d) => d.code === code.toUpperCase()) : undefined);
  const claimed = by(tokenCountry(o.access));
  if (claimed) return { code: claimed.code, how: "claim" };
  const first = by(o.legacy);
  const order = first ? [first, ...o.list.filter((d) => d !== first)] : [...o.list];
  let refusals = 0;
  let error: unknown = null;
  const ask = async (d: Deployment, path: string, init: RequestInit): Promise<Response | null> => {
    try {
      const res = await o.fetch(`${d.api}${path}`, init);
      if (refused(res.status)) refusals += 1;
      return res;
    } catch (e) {
      error = e;
      return null;
    }
  };
  for (const d of order) {
    const res = await ask(d, "/api/v1/users/me", { headers: { Authorization: `Bearer ${o.access}`, "X-Request-ID": newRequestId() } });
    if (res?.ok) return { code: d.code, how: "probe" };
  }
  if (o.refresh) {
    for (const d of order) {
      const res = await ask(d, "/api/v1/auth/refresh", {
        method: "POST", headers: { "content-type": "application/json", "X-Request-ID": newRequestId() }, body: JSON.stringify({ refresh_token: o.refresh }),
      });
      if (res?.ok) return { code: d.code, how: "probe", tokens: (await res.json()) as Tokens };
    }
  }
  const asked = order.length * (o.refresh ? 2 : 1);
  return refusals === asked ? null : { unreachable: true, error: error ?? new Error("No BhojanGo server answered") };
}

export interface SessionState {
  /** "unreachable": signed in on this phone, but the API didn't answer at start (see `failure`). */
  status: "loading" | "signed-out" | "signed-in" | "unreachable";
  /** The country (deployment) requests go to now: the session's market when signed in, else the sign-in screen's. */
  deployment: string;
  /** A session (with its market) is on this phone: the sign-in screen's country no longer moves anything. */
  deploymentStored: boolean;
  /** The country the person (or a QA test link) picked on the sign-in screen; outlives the screen, not the app. */
  signedOutPick: string | null;
  /** Why the start-up check got no answer (LoadError words it); null otherwise. */
  failure: unknown;
  accessToken: string | null;
  user: User | null;
  initialize: () => Promise<void>;
  /** country: the Markets country code of the phone number. Returns the country it went to (a wrong_country answer may have moved it: pass that on to verifyCode). */
  sendCode: (phone: string, country: string) => Promise<string>;
  verifyCode: (phone: string, code: string, country: string) => Promise<void>;
  /** The sign-in screen's country (detected or picked): the server of the NEXT sign-in. Never moves a session. */
  chooseCountry: (country: string) => void;
  /** The person's own pick on the sign-in screen (or a QA test link's country without a session). */
  pickCountry: (country: string) => void;
  /** A new access token from the session's own server; null when it refused (sign out). `sent`: the token the failed request carried. */
  refresh: (sent?: string | null) => Promise<string | null>;
  loadUser: () => Promise<void>;
  signOut: () => Promise<void>;
  deleteAccount: () => Promise<void>;
  /** Store a session. `country`: the server that issued the tokens (sign-in, a QA test link); default: the session's own (a new role's tokens). */
  adopt: (tokens: Tokens, country?: string | null) => Promise<void>;
}

/** An admin account: its second step happens on the admin console, not in the apps. */
export class AdminAccountError extends Error {}

type SignInAnswer = Tokens | { mfa_required: true };

/** R74: an email with an account in more than one country: the sign-in screen asks once which. */
export interface CountryChoice {
  countries: { code: string; name: string }[];
  /** Sign in to that country's account (the others' sessions are ended). */
  pick: (code: string) => Promise<void>;
  /** Neither: every session the sign-in opened is ended. */
  cancel: () => Promise<void>;
}

export interface SessionCoreOptions {
  deployments: readonly Deployment[];
  store: SecureKeys;
  workerUrl: string;
  /** The app's language (the person's choice, else the phone's), raw (language and region); null if none. */
  language: () => Promise<string | null>;
  /** The api client's fetch (timeouts, reachability). */
  apiFetch?: (input: Request) => Promise<Response>;
  /** Refresh and the pre-R61 market check (plain fetch). */
  fetch?: FetchLike;
  onFailure?: ApiConfig["onFailure"];
  /** R62: how long the splash waits on the start-up check (default BOOT_WAIT_MS; tests pass less). */
  bootWaitMs?: number;
}

const quiet = () => undefined;

export function createSessionCore(o: SessionCoreOptions) {
  const list = o.deployments;
  const rawFetch: FetchLike = o.fetch ?? ((input, init) => fetch(input, init));
  const K = SESSION_KEYS;
  const by = (code: string | null | undefined): Deployment | null => (code ? list.find((d) => d.code === String(code).toUpperCase()) ?? null : null);
  const read = (key: string) => o.store.getItemAsync(key).catch(() => null);

  // The signed-out choice (sign-in screen) and the session's market are kept apart: requests go to the session's market
  // whenever there is one, so the sign-in screen can never move a session (or one being stored) to the other server.
  let signedOut: Deployment = chooseDeployment(list, {});
  let sessionCode: string | null = null;
  // Every adopt and sign-out starts a new generation: work of an older one (a refresh, a sign-out, a start-up check that
  // answers late) never writes over a newer session.
  let generation = 0;
  let ending = -1; // the generation a sign-out is ending
  let shown: Deployment = signedOut;
  const listeners = new Set<(d: Deployment) => void>();
  const current = (): Deployment => by(sessionCode) ?? signedOut;
  const emit = () => {
    const now = current();
    if (now.code === shown.code) return;
    shown = now;
    useSession.setState({ deployment: now.code });
    listeners.forEach((l) => l(now));
  };
  const setSignedOut = (code: string | null | undefined) => {
    signedOut = chooseDeployment(list, { stored: code });
    emit();
  };
  const setSessionMarket = (code: string | null) => {
    sessionCode = by(code)?.code ?? null;
    emit();
  };

  // Store writes one at a time (a refresh and a new session's writes never interleave).
  let writes: Promise<unknown> = Promise.resolve();
  const serial = <T>(fn: () => Promise<T>): Promise<T> => {
    const p = writes.then(fn, fn);
    writes = p.catch(quiet);
    return p;
  };
  // Never tokens without their market: the old market goes first and the new one last, so a crash in between leaves no
  // market (restoreMarket then reads the token), never the wrong one.
  const saveSession = async (tokens: Tokens, code: string) => {
    await o.store.deleteItemAsync(K.market).catch(quiet);
    await o.store.setItemAsync(K.access, tokens.access_token);
    await o.store.setItemAsync(K.refresh, tokens.refresh_token);
    await o.store.setItemAsync(K.market, code);
    await o.store.deleteItemAsync(K.legacyMarket).catch(quiet);
  };
  const clearSession = async () => {
    for (const key of [K.access, K.refresh, K.market, K.legacyMarket]) await o.store.deleteItemAsync(key).catch(quiet);
  };

  /** The stored session's server (read once from the store when the app hasn't started the session yet: a background task). */
  async function sessionDeployment(): Promise<Deployment | null> {
    if (sessionCode) return by(sessionCode);
    const access = await read(K.access);
    if (!access) return null;
    const stored = by(await read(K.market));
    const found = stored ?? by(tokenCountry(access));
    if (!found) return null; // initialize asks the servers
    if (!stored) await serial(() => o.store.setItemAsync(K.market, found.code)).catch(quiet);
    if (!sessionCode) setSessionMarket(found.code);
    return found;
  }

  const refreshOnce: () => Promise<string | null> = singleFlight(async (signal): Promise<string | null> => {
    const g = generation;
    const d = await sessionDeployment();
    const refreshToken = await read(K.refresh);
    if (!refreshToken) return null;
    // A session whose market isn't known yet (stored before R61, app not started): an error, not a sign-out; initialize decides it.
    if (!d) throw new Error("The session's server is not known yet");
    const id = newRequestId(); // R28: logged by the API under this id, as every app request is
    const started = Date.now();
    const res = await rawFetch(`${d.api}/api/v1/auth/refresh`, {
      method: "POST",
      headers: { "content-type": "application/json", "X-Request-ID": id },
      body: JSON.stringify({ refresh_token: refreshToken }),
      ...(signal ? { signal } : {}),
    }).catch((e: unknown) => {
      console.info(`[api] ${id} POST /api/v1/auth/refresh ${e instanceof Error ? `${e.name}: ${e.message}` : String(e)} ${Date.now() - started}ms`);
      throw e;
    });
    if (!res.ok) console.info(`[api] ${id} POST /api/v1/auth/refresh ${res.status} ${Date.now() - started}ms`);
    if (g !== generation) return useSession.getState().accessToken; // signed out or another session meanwhile: not ours to judge
    // Our servers down or busy (a deploy's 502, a 429): an error, so the next request tries again.
    // Only the session's own server refusing the refresh token (401/403/422) ends the session (null: sign out).
    if (res.status >= 500 || res.status === 408 || res.status === 429) throw new Error(`The session refresh failed (${res.status})`);
    if (!res.ok) return null;
    const tokens = (await res.json()) as Tokens;
    const kept = await serial(async () => {
      if (g !== generation) return false;
      if (g !== ending) await saveSession(tokens, d.code);
      return true;
    });
    if (!kept || g !== generation) return useSession.getState().accessToken;
    useSession.setState({ accessToken: tokens.access_token });
    return tokens.access_token;
  }, REFRESH_TIMEOUT_MS);

  /** A sign-in step on a country's server, sent there explicitly; a wrong_country answer moves to the country it names, once. */
  async function inCountry<T>(country: string | null | undefined, step: (d: Deployment) => Promise<T>): Promise<{ value: T; country: string }> {
    const r = await withCountryRetry(list, country, async (d) => {
      setSignedOut(d.code);
      return step(d);
    });
    return { value: r.value, country: r.deployment.code };
  }

  // R19: steps that need the session to still work, run before sign-out ends it (push.ts removes this phone's push
  // token). Each is quiet: a failure never stops the sign-out.
  const signOutSteps: (() => Promise<void>)[] = [];
  function beforeSignOut(step: () => Promise<void>): void {
    if (!signOutSteps.includes(step)) signOutSteps.push(step);
  }

  const appLanguage = async (): Promise<string | undefined> => {
    const lang = ((await o.language().catch(() => null)) || "").split("-")[0]?.toLowerCase();
    return lang && /^[a-z]{2}$/.test(lang) ? lang : undefined;
  };

  const useSession: UseBoundStore<StoreApi<SessionState>> = create<SessionState>()((set, get) => ({
    status: "loading",
    deployment: signedOut.code,
    deploymentStored: false,
    signedOutPick: null,
    failure: null,
    accessToken: null,
    user: null,

    // R62: the splash (each app's root layout) waits while status is "loading", so the start-up check never keeps it
    // longer than bootWaitMs: the store read and the network get that long, then the app shows what it knows. A stored
    // session is never dropped for that: it shows "unreachable" (stay signed in, Retry) and the check goes on; when it
    // answers, its result replaces that. The store not even read by then (a hung keystore): the sign-in screen, and the
    // stored session, if the read then finds one, takes over (nothing is deleted).
    initialize: async () => {
      const g = generation;
      const wait = o.bootWaitMs ?? BOOT_WAIT_MS;
      const t0 = Date.now();
      bootLog("session", "check");
      let found: boolean | null = null; // a stored session: null until the store has answered
      let timer: ReturnType<typeof setTimeout> | undefined;
      const late = new Promise<"late">((resolve) => {
        timer = setTimeout(() => resolve("late"), wait);
      });
      const check = checkStored(g, (has) => {
        found = has;
      }).then(
        () => bootLog("session", `${get().status} in ${Date.now() - t0}ms`),
        (e: unknown) => bootLog("session", `check failed ${bootReason(e)}`),
      );
      const first = await Promise.race([check.then(() => "done" as const), late]);
      clearTimeout(timer);
      if (first === "done" || g !== generation || get().status !== "loading") return;
      if (found) {
        bootLog("session", `no answer in ${wait}ms: unreachable, kept`);
        set({ status: "unreachable", failure: new BootWaitError(wait) });
      } else {
        bootLog("session", `store not read in ${wait}ms: signed-out for now`);
        set({ status: "signed-out", failure: null });
      }
    },

    sendCode: async (phone, country) => {
      // The app's language: the code's SMS is written in it when the country offers it (the API checks).
      const language = ((await o.language().catch(() => null)) || "").split("-")[0]?.toLowerCase() || undefined;
      const sent = await inCountry(country, async (d) => {
        unwrap(await api.core.POST("/api/v1/auth/send-otp", { baseUrl: d.api, body: { phone, country: d.code, language } }));
      });
      return sent.country;
    },

    chooseCountry: (country) => setSignedOut(country),

    pickCountry: (country) => {
      set({ signedOutPick: by(country)?.code ?? null });
      setSignedOut(country);
    },

    verifyCode: async (phone, code, country) => {
      const { value: tokens, country: issuedBy } = await inCountry(country, async (d) =>
        unwrap(await api.core.POST("/api/v1/auth/phone", { baseUrl: d.api, body: { phone, otp: code, country: d.code } })) as Tokens);
      await get().adopt(tokens, issuedBy);
    },

    // One refresh at a time: a refresh token works once, and using it twice ends the session. R27: never longer than
    // REFRESH_TIMEOUT_MS (refresh.ts); a timeout is an error, not a sign-out. A request that carried no token or another
    // token than the session's (sent before this session or before a refresh) is not retried: its address may be the other
    // server's, and the current token must never go there. It just fails (onSignedOut ignores it); the screen loads again.
    refresh: (sent): Promise<string | null> => {
      const now = get().accessToken;
      if (sent !== undefined && sent !== now) return Promise.resolve(null);
      return refreshOnce();
    },

    loadUser: async () => {
      const g = generation;
      const user = unwrap(await api.core.GET("/api/v1/users/me"));
      if (g === generation) set({ user }); // an older session's late answer never names the account of a newer one
    },

    signOut: async () => {
      const g = ++generation;
      ending = g; // a refresh from here on (a sign-out step's) keeps its tokens in memory only: they are never stored again
      const d = by(sessionCode);
      if (get().accessToken) {
        for (const step of signOutSteps) await step().catch(quiet);
        // The token as it is now (a step may have refreshed it), added by the client: the server revokes this session.
        await api.core.POST("/api/v1/auth/logout", d ? { baseUrl: d.api } : {}).catch(quiet);
      }
      if (g !== generation) return; // a new session was stored meanwhile: it stays
      await serial(async () => (g === generation ? clearSession() : undefined));
      if (g !== generation) return;
      sessionCode = null;
      set({ status: "signed-out", accessToken: null, user: null, deploymentStored: false });
      emit();
    },

    adopt: async (tokens, country) => {
      const code = by(country)?.code ?? by(sessionCode)?.code ?? current().code;
      const g = ++generation;
      // The market and token are the session's at once, before anything is awaited: from here every request goes to the
      // server that issued these tokens, whatever the sign-in screen does meanwhile.
      setSessionMarket(code);
      set({ accessToken: tokens.access_token, deploymentStored: true });
      await serial(async () => (g === generation ? saveSession(tokens, code) : undefined));
      if (g !== generation) return;
      await get().loadUser();
      if (g === generation) set({ status: "signed-in", failure: null });
    },

    deleteAccount: async () => {
      const email = get().user?.email;
      unwrap(await api.core.DELETE("/api/v1/users/me"));
      if (email) await forget(email); // R74: the phone keeps no trace of a deleted account's email
      await get().signOut();
    },
  }));

  const api = createApi({
    coreUrl: () => current().api,
    realtimeUrl: () => current().realtime,
    workerUrl: () => o.workerUrl,
    getAccessToken: () => useSession.getState().accessToken,
    refreshAccessToken: (sent) => useSession.getState().refresh(sent),
    // Only a refusal of the session's own current token signs out: a late 401 of a request made before this session
    // (signed out, or with an older session's token) never ends it.
    onSignedOut: (sent) => {
      const now = useSession.getState().accessToken;
      if (now && (sent === undefined || sent === now)) void useSession.getState().signOut();
    },
    ...(o.onFailure ? { onFailure: o.onFailure } : {}),
    ...(o.apiFetch ? { fetch: o.apiFetch } : {}),
  });

  // The start-up check (initialize): the stored session, its market and the account. `stored` hears whether there is one.
  async function checkStored(g: number, stored: (has: boolean) => void): Promise<void> {
    const set = useSession.setState;
    const get = useSession.getState;
    let access = await read(K.access);
    bootLog("session", access ? "stored" : "none stored");
    if (g !== generation) return; // a session was stored meanwhile (a QA test link): it is the session now
    stored(Boolean(access));
    if (!access) {
      set({ status: "signed-out", failure: null });
      return;
    }
    // Tokens belong to the server they came from: its market is stored beside them. Never the phone's.
    let code = by(await read(K.market))?.code ?? null;
    if (!code) {
      const refreshToken = await read(K.refresh);
      bootLog("session", "market unknown: asking the servers");
      const found = await restoreMarket({ list, access, refresh: refreshToken, legacy: await read(K.legacyMarket), fetch: fetchWithin(rawFetch) });
      if (g !== generation) return;
      if (found && "unreachable" in found) {
        set({ status: "unreachable", failure: found.error }); // stay signed in; Retry runs initialize again
        return;
      }
      if (!found) { // every server refused these tokens: the session is over (not because its market was missing)
        await serial(clearSession);
        if (g === generation) set({ status: "signed-out", accessToken: null, user: null, deploymentStored: false, failure: null });
        return;
      }
      code = found.code;
      const tokens = found.tokens ?? (refreshToken ? { access_token: access, refresh_token: refreshToken } : null);
      await serial(async () => {
        if (g !== generation) return;
        if (tokens) await saveSession(tokens, found.code);
        else await o.store.setItemAsync(K.market, found.code);
      });
      if (tokens) access = tokens.access_token;
      if (g !== generation) return;
    }
    setSessionMarket(code);
    set({ accessToken: access, deploymentStored: true });
    try {
      await get().loadUser();
      if (g === generation) set({ status: "signed-in", failure: null });
    } catch (e) {
      if (g !== generation) return;
      // R9: no answer (offline, our servers down, a request that hung): stay signed in and say so (the root layouts show
      // UnreachableScreen; its Retry calls initialize again). Only the session's own server refusing it signs this phone out.
      if (!(e instanceof ApiError)) {
        set({ status: "unreachable", failure: e });
        return;
      }
      await get().signOut();
    }
  }

  // ── email sign-in (round 8, D5; R74: every country's server) ──
  // An email says nothing about its country, and each country's accounts live only on its own server. So a sign-in,
  // "email me a code" and "forgot password" go to every server (the sign-in screen's first) and the one with the account
  // answers: the API's answers are the same whether or not an email has an account there, so this asks nothing new of
  // it. A new account still goes to the sign-in screen's country. The tokens are stored with the server that issued them.
  async function adoptAnswer(answer: SignInAnswer, country: string): Promise<void> {
    if ("mfa_required" in answer && answer.mfa_required) throw new AdminAccountError("admin");
    await useSession.getState().adopt(answer as Tokens, country);
  }
  type Tried<T> = { d: Deployment; ok: true; value: T } | { d: Deployment; ok: false; error: unknown };
  const attempt = <T,>(d: Deployment, step: (d: Deployment) => Promise<T>): Promise<Tried<T>> =>
    step(d).then((value): Tried<T> => ({ d, ok: true, value }), (error: unknown): Tried<T> => ({ d, ok: false, error }));
  /** Every server but `skip`, the sign-in screen's first. */
  const servers = (skip?: string) => [signedOut, ...list.filter((d) => d.code !== signedOut.code)].filter((d) => d.code !== skip);
  const plain = (e: unknown) => e instanceof ApiError && (e.code === "INVALID_CREDENTIALS" || e.code === "CODE_INVALID");
  /** No server took it: the answer that tells the person something (locked, too many tries, unreachable), in server
   * order; a plain "wrong email or password / code" only when every server said just that. */
  const bestError = (tried: Tried<unknown>[]): unknown => {
    const failed = tried.flatMap((t) => (t.ok ? [] : [t.error]));
    return failed.find((e) => !plain(e)) ?? failed[0];
  };

  // The country each email last signed in to on this phone (kept with the session keys). A returning person's sign-in
  // goes to that server alone: a password sent to a server without the account counts there as a wrong one (the
  // lockout is kept per email, account or not), so asking every server each time would lock the email there.
  const hintKey = "email_countries";
  const norm = (email: string) => email.trim().toLowerCase();
  const hints = async (): Promise<Record<string, string>> => {
    try { return JSON.parse((await read(hintKey)) ?? "{}") as Record<string, string>; } catch { return {}; }
  };
  const remember = async (email: string, code: string) => {
    const all = { ...(await hints()), [norm(email)]: code };
    const kept = Object.fromEntries(Object.entries(all).slice(-10)); // a few people on one phone at most
    await o.store.setItemAsync(hintKey, JSON.stringify(kept)).catch(quiet);
  };

  const forget = async (email: string) => {
    const all = await hints();
    delete all[norm(email)];
    await o.store.setItemAsync(hintKey, JSON.stringify(all)).catch(quiet);
  };

  /** Accounts on more than one server answered: the person picks the country once; the other sessions are ended. */
  const countryChoice = (email: string, found: { d: Deployment; value: SignInAnswer }[]): CountryChoice => {
    const end = (keep: string | null) => Promise.all(found.map(async ({ d, value }) => {
      if (d.code === keep || !("access_token" in value)) return;
      await rawFetch(`${d.api}/api/v1/auth/logout`, { method: "POST", headers: { Authorization: `Bearer ${value.access_token}` } }).catch(quiet);
    })).then(quiet);
    return {
      countries: found.map(({ d }) => ({ code: d.code, name: d.name })),
      pick: async (code: string) => {
        const chosen = found.find(({ d }) => d.code === code);
        if (!chosen) throw new Error(`no account in ${code}`);
        await end(code);
        await adoptAnswer(chosen.value, code);
        await remember(email, code);
      },
      cancel: () => end(null),
    };
  };
  /** A sign-in: the email's remembered country alone first; else (or a plain "wrong" there) every other server. One
   * account signs in; accounts in more than one country return the choice. */
  async function signInAnywhere(email: string, step: (d: Deployment) => Promise<SignInAnswer>): Promise<CountryChoice | null> {
    const hinted = by((await hints())[norm(email)]);
    const tried: Tried<SignInAnswer>[] = [];
    if (hinted) {
      const first = await attempt(hinted, step);
      tried.push(first);
      if (!first.ok && !plain(first.error)) throw first.error; // locked, too many tries, unreachable: the account's own server said so
    }
    if (!tried.some((t) => t.ok)) tried.push(...(await Promise.all(servers(hinted?.code).map((d) => attempt(d, step)))));
    const found = tried.flatMap((t) => (t.ok ? [{ d: t.d, value: t.value }] : []));
    // An admin account (its second step is on the admin console) never hides an app account in the other country.
    const usable = found.filter(({ value }) => "access_token" in value);
    if (!found.length) throw bestError(tried);
    if (!usable.length) throw new AdminAccountError("admin");
    if (usable.length > 1) return countryChoice(email, usable);
    await adoptAnswer(usable[0]!.value, usable[0]!.d.code);
    await remember(email, usable[0]!.d.code);
    return null;
  }
  /** Sent to every server (each answers the same with or without an account). Too many codes anywhere is that answer
   * (the limit is kept per email, account or not); a server that couldn't be reached makes it "maybe": the code or link
   * may not come. */
  async function sendEverywhere(step: (d: Deployment) => Promise<void>): Promise<{ maybe: boolean }> {
    const tried = await Promise.all(servers().map((d) => attempt(d, step)));
    const failed = tried.flatMap((t) => (t.ok ? [] : [t.error]));
    const limited = failed.find((e) => e instanceof ApiError && e.status === 429);
    if (limited) throw limited;
    if (failed.length === tried.length) throw bestError(tried);
    return { maybe: failed.length > 0 };
  }
  const emailAuth = {
    signIn: (email: string, password: string) => signInAnywhere(email, async (d) =>
      unwrap(await api.core.POST("/api/v1/auth/login", { baseUrl: d.api, body: { email, password } })) as SignInAnswer),
    /** A new account, in `country` (the detected one); returns the country whose server has it pending (a wrong_country
     * answer may have moved it): its code is checked there. */
    signUp: async (email: string, password: string, country: string): Promise<string> => {
      const language = await appLanguage();
      const r = await inCountry(country, async (d) => {
        unwrap(await api.core.POST("/api/v1/auth/email/sign-up", { baseUrl: d.api, body: { email, password, country: d.code, language } }));
      });
      return r.country;
    },
    sendCode: async (email: string) => {
      const language = await appLanguage();
      return sendEverywhere(async (d) => {
        unwrap(await api.core.POST("/api/v1/auth/email/code", { baseUrl: d.api, body: { email, language } }));
      });
    },
    /** The code from "email me a code" (only the server that sent it knows it; with accounts in both countries each
     * email names its country, so the code typed is the choice), or, with `country` (signUp's answer), the code that
     * finishes a new account there. */
    verify: (email: string, code: string, country?: string) => {
      const step = async (d: Deployment) =>
        unwrap(await api.core.POST("/api/v1/auth/email/verify", { baseUrl: d.api, body: { email, code } })) as SignInAnswer;
      if (!country) return signInAnywhere(email, step);
      return inCountry(country, step).then(async (r) => {
        await adoptAnswer(r.value, r.country);
        await remember(email, r.country);
        return null;
      });
    },
    forgot: async (email: string) => {
      const language = await appLanguage();
      return sendEverywhere(async (d) => {
        unwrap(await api.core.POST("/api/v1/auth/password/forgot", { baseUrl: d.api, body: { email, language } }));
      });
    },
  };

  return {
    useSession,
    api,
    emailAuth,
    beforeSignOut,
    sessionDeployment,
    /** Where requests go now: the session's market, else the sign-in screen's country. */
    current,
    /** The country requests go to now (US, IN). */
    activeCountry: () => current().code,
    /** Hear a change of country (the locale store loads that country's directory). */
    onDeploymentChange(listener: (d: Deployment) => void): () => void {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
  };
}
