// Typed clients for the three services, generated from their OpenAPI documents
// (packages/api-client/openapi, written by backend/tools/dump_openapi.py).
// Regenerate after an API change:
//   cd backend && uv run python tools/dump_openapi.py && pnpm --filter @bhojango/api-client generate
import createClient, { type Client, type Middleware } from "openapi-fetch";

import type { components as CoreComponents, paths as CorePaths } from "./schema/core";
import type { components as RealtimeComponents, paths as RealtimePaths } from "./schema/realtime";
import type { components as WorkerComponents, paths as WorkerPaths } from "./schema/worker";

export type { CorePaths, RealtimePaths, WorkerPaths };
export type CoreSchemas = CoreComponents["schemas"];
export type RealtimeSchemas = RealtimeComponents["schemas"];
export type WorkerSchemas = WorkerComponents["schemas"];

/** Order status names (P11). Apps use these; the older names are gone. */
export type OrderStatus =
  | "pending_payment" | "placed" | "accepted" | "preparing" | "almost_ready" | "ready" | "picked_up" | "delivered" | "cancelled";

export const ACTIVE_STATUSES: OrderStatus[] = ["placed", "accepted", "preparing", "almost_ready", "ready", "picked_up"];

/**
 * R80: the server's clock, from the Date header of the API's answers. A countdown to a server deadline (accept by,
 * offer expires, price held until) counts on server time, so a phone whose clock is off, in any time zone, still shows
 * the real time left. 0 skew until an answer with a usable header arrives (a browser can't read Date cross-origin).
 */
let clockSkew = 0;
let known = false;

/** The server's time minus this device's, from a Date header (whole seconds) and when the request went out and came back. */
export function skewFrom(dateHeader: string | null | undefined, sentAt: number, receivedAt: number): number | null {
  const server = dateHeader ? Date.parse(dateHeader) : NaN;
  if (!Number.isFinite(server)) return null;
  if (receivedAt - sentAt > 10_000) return null; // a slow answer says little about the clock
  // The header is truncated to the second: its middle is half a second later.
  return Math.round(server + 500 - (sentAt + receivedAt) / 2);
}

/** Note an answer's Date header. */
export function noteServerDate(dateHeader: string | null | undefined, sentAt: number, receivedAt: number): void {
  const s = skewFrom(dateHeader, sentAt, receivedAt);
  if (s === null) return;
  clockSkew = s;
  known = true;
}

/** The server's time minus this device's (ms), 0 until known. */
export function serverSkew(): number {
  return clockSkew;
}

/** Whether an answer has told us the server's time yet. */
export function serverClockKnown(): boolean {
  return known;
}

/** Now, on the server's clock (ms since the epoch). */
export function serverNow(now: number = Date.now()): number {
  return now + clockSkew;
}

/** Whole seconds from now (server time) until `deadline` (an ISO time in any zone), never below 0; null without one. */
export function secondsUntil(deadline: string | null | undefined, now: number = Date.now()): number | null {
  if (!deadline) return null;
  const due = Date.parse(deadline);
  if (!Number.isFinite(due)) return null;
  return Math.max(0, Math.ceil((due - serverNow(now)) / 1000));
}

/** For tests only. */
export function resetServerClock(): void {
  clockSkew = 0;
  known = false;
}

/** A service address, or a function that says it now. */
export type BaseUrl = string | (() => string);

/** The address in front of every path of a service whose address can change (see `rebaseTo`). */
const PLACEHOLDER = { core: "http://core.bhojango.invalid", realtime: "http://realtime.bhojango.invalid", worker: "http://worker.bhojango.invalid" };

/**
 * `request` with its placeholder address replaced by the current one (a request that has none is returned as it is).
 * Built field by field with the body read out: a browser refuses a new Request from a Request whose body is a stream
 * unless it says `duplex: "half"`, which breaks every POST.
 */
export async function rebaseTo(request: Request, placeholder: string, current: string): Promise<Request> {
  if (!request.url.startsWith(placeholder)) return request;
  const url = current.replace(/\/+$/, "") + request.url.slice(placeholder.length);
  const body = request.method === "GET" || request.method === "HEAD" ? undefined : await request.arrayBuffer();
  return new Request(url, {
    method: request.method, headers: request.headers, body, credentials: request.credentials, signal: request.signal,
  });
}

export interface ApiConfig {
  /**
   * e.g. http://localhost:8001 (core_api), :8004 (realtime), :8006 (worker). A function is read on every
   * request (the apps: the signed-in country's deployment can change, spec 03 section 4).
   */
  coreUrl: BaseUrl;
  realtimeUrl: BaseUrl;
  workerUrl: BaseUrl;
  /** The current access token, if signed in. */
  getAccessToken: () => string | null | undefined;
  /**
   * Called once on a 401; return a new access token (after refreshing) or null to give up. `sent` (R61): the token the
   * refused request carried (null: none), so a session that has moved on (a new sign-in) answers with its current token.
   */
  refreshAccessToken?: (sent: string | null) => Promise<string | null>;
  /**
   * R27: how long a request waits for the shared refresh before it fails (default
   * REFRESH_WAIT_MS). A refresh that never settles must not hold every later request.
   */
  refreshWaitMs?: number;
  /** Called when the session can't be refreshed (sign the person out). `sent` (R61): the refused request's token, as above. */
  onSignedOut?: (sent: string | null) => void;
  /** The fetch to send requests with (the apps' gives up a GET that hangs: mobile-core timeoutFetch). */
  fetch?: (input: Request) => Promise<Response>;
  /**
   * A browser client whose session is in httpOnly cookies (R22 S8: the website, "web"):
   * every request carries the cookies (credentials "include"), a change says which client
   * it is (X-Session), and no request has an Authorization header. refreshAccessToken then
   * returns any non-null string when the session was refreshed. The apps leave it unset and
   * send their token.
   */
  session?: "web" | "admin";
  /**
   * R28: hears every request that failed: no answer at all (`error`), or an error status. Its
   * `id` is the X-Request-ID the client sent, which the API logs, so the app's log line can be
   * matched to the API's (or shown never to have reached it).
   */
  onFailure?: (failure: ApiFailure) => void;
}

/** R28: a failed request, as the client saw it. */
export interface ApiFailure {
  id: string;
  method: string;
  path: string;
  /** The answer's status; absent when no answer came (`error` says why). */
  status?: number;
  error?: string;
  /** How long it took, in ms. */
  ms: number;
}

/** A request id: random, short enough to read in a log line. */
export function newRequestId(): string {
  const c = (globalThis as { crypto?: { randomUUID?: () => string } }).crypto;
  if (c?.randomUUID) return c.randomUUID();
  let id = "";
  for (let i = 0; i < 32; i++) id += Math.floor(Math.random() * 16).toString(16);
  return id;
}

export interface Api {
  core: Client<CorePaths>;
  realtime: Client<RealtimePaths>;
  worker: Client<WorkerPaths>;
}

/** An error from the API, with the human message the backend sent. */
export class ApiError extends Error {
  // Fields written out (not constructor parameter properties) so node --test can strip the types.
  status: number;
  code?: string;
  body?: unknown;
  constructor(status: number, message: string, code?: string, body?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.body = body;
  }
}

/** The message to show a person: the API's detail (string or {code, message}) or a fallback. */
export function errorMessage(body: unknown, fallback = "Something went wrong. Please try again."): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  return fallback;
}

/**
 * Why POST /pricing/quote refused a bag (its 422 detail). `code` MIN_ORDER: the bag
 * is under the zone's minimum; `zone`, `amount` and `currency` are there for the
 * client to word it in its language and format the amount with its own formatter
 * (`message` is the English text). `tip_presets`: the city's tip buttons, sent once
 * the rules are known, so a refused bag still shows them.
 */
export interface QuoteRefusal {
  code: string;
  message: string;
  zone?: string | null;
  amount?: string | null;
  currency?: string | null;
  tip_presets?: CoreSchemas["TipPresetsOut"] | null;
  /** R27, code KITCHEN_CLOSED: why (availability's reason_code), when orders can next come in, on whose clock. */
  reason_code?: string | null;
  opens_at?: string | null;
  time_zone?: string | null;
  closed_note?: string | null;
}

/** The refusal in an error body from POST /pricing/quote, or null. */
export function quoteRefusal(body: unknown): QuoteRefusal | null {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (!detail || typeof detail !== "object" || Array.isArray(detail)) return null;
  const d = detail as Partial<QuoteRefusal>;
  return typeof d.code === "string" ? { ...d, code: d.code, message: String(d.message ?? "") } : null;
}

/** Throw ApiError for a failed openapi-fetch result; return its data otherwise. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    const body = result.error;
    const detail = (body as { detail?: { code?: string } } | null)?.detail;
    throw new ApiError(result.response.status, errorMessage(body), typeof detail === "object" ? detail?.code : undefined, body);
  }
  return result.data as T;
}

/** R27: the longest a request waits for a token refresh (the apps' refresh itself gives up at 15 s). */
export const REFRESH_WAIT_MS = 20000;

/** The token refresh didn't settle in time: the request fails (the person stays signed in). */
export class RefreshWaitError extends Error {
  constructor(ms: number) {
    super(`No new session in ${Math.round(ms / 1000)} s`);
    this.name = "RefreshWaitError";
  }
}

/** R28: the longest a network retry may take before it fails like the first try. */
export const NET_RETRY_WAIT_MS = 15000;

/**
 * R28: may this request go again after no answer? Reads, the price quote (it only reads), and changes
 * that carry an idempotency key (the server does them once). Never another change.
 */
export function retrySafe(request: Request): boolean {
  if (request.method === "GET" || request.method === "HEAD") return true;
  if (request.headers.has("X-Idempotency-Key")) return true;
  return request.method === "POST" && new URL(request.url).pathname.endsWith("/pricing/quote");
}

function withinMs<T>(p: Promise<T>, ms: number): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error(`No answer in ${Math.round(ms / 1000)} s`)), ms);
  });
  return Promise.race([p, late]).finally(() => clearTimeout(timer));
}

/** `p`, or a RefreshWaitError after `ms` (its timer is always cleared). */
function within<T>(p: Promise<T>, ms: number): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new RefreshWaitError(ms)), ms);
  });
  return Promise.race([p, late]).finally(() => clearTimeout(timer));
}

/**
 * R28: the answer a middleware hands back must be an instance of this runtime's global Response, or
 * openapi-fetch throws "onResponse: must return new Response() when modifying the response". On a phone
 * the fetch behind the retry (React Native's / Expo's) returns a response of another class: the retry
 * after the 15-minute access token expired got its 200 and then failed, so the bag said "Can't reach
 * BhojanGo" after sitting idle (QA, R28: API log 401 -> refresh 200 -> retry 200; app: that error).
 * The answer is copied into a global Response (same status, headers and body).
 * R77 (Moto, Play v5): a JSON or text answer is copied as text, never as bytes. React Native's global Response is the
 * whatwg-fetch polyfill, which reads an ArrayBuffer body one byte per character (Latin-1): after a token refresh the
 * orders list said "2 Ã\u0097 Appam" for "2 × Appam", and any Hindi or Telugu name would break the same way.
 */
export async function asResponse(got: Response): Promise<Response> {
  if (got instanceof Response) return got;
  const other: Pick<Response, "status" | "statusText" | "headers" | "arrayBuffer" | "text"> = got;
  const empty = other.status === 204 || other.status === 205 || other.status === 304;
  const type = other.headers.get("content-type") ?? "";
  const textual = type === "" || /json|text|xml|urlencoded/i.test(type);
  const body = empty ? null : textual ? await other.text() : await other.arrayBuffer();
  return new Response(body, { status: other.status, statusText: other.statusText, headers: new Headers(other.headers) });
}

export function createApi(config: ApiConfig): Api {
  // One refresh per token the refused requests carried (R61: a 401 of a request with no token or an older one must not
  // decide for the requests that carried the current one).
  const refreshing = new Map<string, Promise<string | null>>();
  // R27: an unread copy of each request that may need a retry after a 401. Sending a request reads
  // its body, and a request whose body was read can't be copied any more; rebuilding the retry from
  // the sent request threw ("already used"), so every POST after the 15-minute access token expired
  // failed once as "Can't reach BhojanGo" (the bag couldn't price or pay). Kept per request, freed
  // with it.
  const unsent = new WeakMap<Request, Request>();
  // R61: requests whose token was read with their address (a function address: see `where`).
  const tokenRead = new WeakSet<Request>();
  // R28: every request carries an X-Request-ID; a failure is reported with it (onFailure).
  const started = new WeakMap<Request, number>();
  const report = (request: Request, more: { status?: number; error?: string }) => {
    if (!config.onFailure) return;
    let path = request.url;
    try {
      path = new URL(request.url).pathname;
    } catch {
      /* keep the url */
    }
    config.onFailure({ id: request.headers.get("X-Request-ID") ?? "", method: request.method, path,
      ms: Date.now() - (started.get(request) ?? Date.now()), ...more });
  };
  const trace: Middleware = {
    onRequest({ request }) {
      // Not from a browser session (the website, admin): a custom header would make every read
      // a CORS preflight. Their requests still get an id from the API (its response says it).
      if (!config.session && !request.headers.has("X-Request-ID")) request.headers.set("X-Request-ID", newRequestId());
      started.set(request, Date.now());
      // An unread copy of a change, for a retry (sending reads the body; a read body can't be copied).
      if (!config.session && request.method !== "GET" && request.method !== "HEAD") unsent.set(request, request.clone());
      return request;
    },
    onResponse({ request, response }) {
      if (response.status >= 400) report(request, { status: response.status });
      return undefined;
    },
    async onError({ request, error }) {
      report(request, { error: error instanceof Error ? `${error.name}: ${error.message}` : String(error) });
      // R28: no answer at all (a dropped connection: fetch's TypeError, not our timeout) on a request that
      // is safe to send again: once more, as its own request ("<id>-n"). The failed connection is gone
      // from the pool, so the retry opens a new one. Never for the website (it has its own browser).
      if (config.session || !(error instanceof TypeError) || !retrySafe(request) || request.headers.get("X-Net-Retry")) return undefined;
      const again = new Request(unsent.get(request) ?? request, { headers: new Headers(request.headers) });
      unsent.delete(request);
      again.headers.set("X-Net-Retry", "1");
      const first = request.headers.get("X-Request-ID");
      if (first) again.headers.set("X-Request-ID", `${first}-n`);
      started.set(again, Date.now());
      try {
        return await asResponse(await withinMs((config.fetch ?? fetch)(again), NET_RETRY_WAIT_MS));
      } catch (e) {
        report(again, { error: e instanceof Error ? `${e.name}: ${e.message}` : String(e) });
        return e instanceof Error ? e : new Error(String(e));
      }
    },
  };
  const auth: Middleware = {
    onRequest({ request }) {
      if (config.session) {
        // Reads go as "simple" requests (no CORS preflight before each one): core_api takes the
        // website's cookie for them. A change names its client, which core_api requires (CSRF).
        if (request.method !== "GET" && request.method !== "HEAD") request.headers.set("X-Session", config.session);
        return request;
      }
      if (tokenRead.has(request)) return request; // the address step already read the token, at the same moment as the address
      const token = config.getAccessToken();
      if (token && !request.headers.has("Authorization")) request.headers.set("Authorization", `Bearer ${token}`);
      return request;
    },
    // Return nothing to keep the response as it is (openapi-fetch's contract).
    async onResponse({ request, response }) {
      if (response.status !== 401 || !config.refreshAccessToken || request.headers.get("X-Retried") === "1") return undefined;
      if (request.url.includes("/auth/")) return undefined; // sign-in and refresh answer 401 themselves
      // One refresh shared by concurrent requests; cleared once it settles, and never awaited
      // longer than refreshWaitMs: a refresh that hangs fails this request instead of freezing
      // it and every request after it (R27, the kitchen board's silent stall).
      const sent = request.headers.get("Authorization")?.replace(/^Bearer /, "") || null;
      const key = sent ?? "";
      let shared = refreshing.get(key);
      if (!shared) {
        const run: Promise<string | null> = within(Promise.resolve().then(() => config.refreshAccessToken!(sent)),
          config.refreshWaitMs ?? REFRESH_WAIT_MS).finally(() => {
          if (refreshing.get(key) === run) refreshing.delete(key);
        });
        refreshing.set(key, run);
        shared = run;
      }
      const token = await shared;
      if (!token) {
        config.onSignedOut?.(sent);
        return undefined;
      }
      const retry = new Request(unsent.get(request) ?? request, { headers: new Headers(request.headers) });
      unsent.delete(request);
      if (!config.session) retry.headers.set("Authorization", `Bearer ${token}`);
      retry.headers.set("X-Retried", "1");
      // The retry is its own request in the API's log: the first id with "-r".
      const first = request.headers.get("X-Request-ID");
      if (first) retry.headers.set("X-Request-ID", `${first}-r`);
      started.set(retry, Date.now());
      try {
        return asResponse(await (config.fetch ?? fetch)(retry));
      } catch (e) {
        report(retry, { error: e instanceof Error ? `${e.name}: ${e.message}` : String(e) });
        throw e;
      }
    },
  };
  const custom = {
    ...(config.fetch ? { fetch: config.fetch } : {}),
    ...(config.session ? { credentials: "include" as const } : {}),
  };
  // An address given as a function is put in at each request (the first middleware), so everything after
  // it, including the retries, already has the current one.
  const base = (u: BaseUrl, placeholder: string) => (typeof u === "string" ? u : placeholder);
  // R61: the address and the token are read at the same moment (before anything is awaited): a request started just before
  // a new session of the other server was stored kept the old address but picked up the new token in the auth step after it.
  const where = (u: BaseUrl, placeholder: string): Middleware => ({
    onRequest: async ({ request }) => {
      if (typeof u === "string") return request;
      const target = u();
      const token = config.session || request.headers.has("Authorization") ? undefined : config.getAccessToken();
      if (token) request.headers.set("Authorization", `Bearer ${token}`);
      const rebased = await rebaseTo(request, placeholder, target);
      if (!config.session) tokenRead.add(rebased); // signed out at that moment stays signed out (the auth step adds nothing)
      return rebased;
    },
  });
  const core = createClient<CorePaths>({ baseUrl: base(config.coreUrl, PLACEHOLDER.core), ...custom });
  const realtime = createClient<RealtimePaths>({ baseUrl: base(config.realtimeUrl, PLACEHOLDER.realtime), ...custom });
  const worker = createClient<WorkerPaths>({ baseUrl: base(config.workerUrl, PLACEHOLDER.worker), ...custom });
  core.use(where(config.coreUrl, PLACEHOLDER.core));
  realtime.use(where(config.realtimeUrl, PLACEHOLDER.realtime));
  worker.use(where(config.workerUrl, PLACEHOLDER.worker));
  // R80: every answer's Date header keeps the server's clock (clock.ts), for countdowns to server deadlines.
  const sentAt = new WeakMap<Request, number>();
  const clock: Middleware = {
    onRequest({ request }) {
      sentAt.set(request, Date.now());
      return undefined;
    },
    onResponse({ request, response }) {
      const received = Date.now();
      noteServerDate(response.headers.get("date"), sentAt.get(request) ?? received, received);
      return undefined;
    },
  };
  // trace first: it sees the final answer, after auth's retry (middleware answers run in reverse).
  for (const c of [core, realtime, worker] as Client<never>[]) c.use(trace, auth, clock);
  return { core, realtime, worker };
}
