// Spec 03 section 4: which deployment (server) a session talks to. Each country has its own: the
// phone's country picks the api and realtime addresses, from config/markets.json for this build's
// environment. Pure (no React Native, no JSON import): markets.ts supplies the file, the tests their own.
import { ApiError } from "@bhojango/api-client";

/** One country's entry in config/markets.json. */
export interface MarketEntry {
  name: string;
  phone_code: string;
  currency: string;
  web: string;
  admin: string;
  api: string;
  realtime: string;
}
export type MarketsFile = Record<string, Record<string, MarketEntry>>;

/** A country a session can sign in to: its code and where its servers are. */
export interface Deployment extends MarketEntry {
  /** US, IN */
  code: string;
}

/** The section of markets.json for an app environment: production names -> production, qa -> qa, else local. */
export function marketsKey(appEnv: string): "production" | "qa" | "local" {
  const v = String(appEnv || "").trim().toLowerCase();
  if (v === "production" || v === "prod") return "production";
  return v === "qa" ? "qa" : "local";
}

/**
 * The countries of this build, in the file's order. A local build may override with EXPO_PUBLIC_CORE_URL /
 * EXPO_PUBLIC_REALTIME_URL (one stack for both countries); never a QA or production build.
 */
export function deploymentsFor(file: MarketsFile, appEnv: string, override: { core?: string; realtime?: string } = {}): Deployment[] {
  const key = marketsKey(appEnv);
  const section = file[key];
  if (!section) throw new Error(`markets.json has no "${key}" section`);
  return Object.entries(section).map(([code, entry]) => ({
    ...entry,
    code,
    ...(key === "local" && override.core ? { api: override.core } : {}),
    ...(key === "local" && override.realtime ? { realtime: override.realtime } : {}),
  }));
}

/** The country to start from: the stored one, else the detected one, else the first in the file. */
export function chooseDeployment(list: readonly Deployment[], opts: { stored?: string | null; detected?: string | null }): Deployment {
  const by = (code?: string | null) => (code ? list.find((d) => d.code === code.toUpperCase()) : undefined);
  const first = list[0];
  if (!first) throw new Error("no countries in markets.json");
  return by(opts.stored) ?? by(opts.detected) ?? first;
}

/** The country a 409 wrong_country answer sends the person to, if we know it; null for any other error. */
export function wrongCountryTarget(err: unknown, list: readonly Deployment[]): Deployment | null {
  if (!(err instanceof ApiError) || err.status !== 409 || err.code !== "wrong_country") return null;
  const body = err.body as { country?: string; site?: { api?: string } } | undefined;
  const byCode = body?.country ? list.find((d) => d.code === String(body.country).toUpperCase()) : undefined;
  return byCode ?? (body?.site?.api ? list.find((d) => d.api === body.site!.api) : undefined) ?? null;
}

/**
 * Run `attempt` against the country's deployment; a wrong_country answer moves to the deployment it names and
 * runs `attempt` once more there. A second wrong_country (or any other error) is thrown as it is.
 * `deployment` in the result is where it finally worked.
 */
export async function withCountryRetry<T>(
  list: readonly Deployment[],
  code: string | null | undefined,
  attempt: (d: Deployment) => Promise<T>,
): Promise<{ value: T; deployment: Deployment }> {
  const start = chooseDeployment(list, { stored: code });
  try {
    return { value: await attempt(start), deployment: start };
  } catch (e) {
    const target = wrongCountryTarget(e, list);
    if (!target || target.code === start.code) throw e;
    return { value: await attempt(target), deployment: target };
  }
}
