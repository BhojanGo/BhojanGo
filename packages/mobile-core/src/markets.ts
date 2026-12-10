// config/markets.json (repo root) for this build: Metro bundles it; the tests use deployment.ts with their own.
import file from "../../../config/markets.json";
import { appEnv } from "./env";
import { deploymentsFor, type Deployment, type MarketsFile } from "./deployment";

/** The countries of this build's environment (a local build may override both with EXPO_PUBLIC_CORE_URL / _REALTIME_URL). */
export const DEPLOYMENTS: Deployment[] = deploymentsFor(file as MarketsFile, appEnv(), {
  core: process.env.EXPO_PUBLIC_CORE_URL,
  realtime: process.env.EXPO_PUBLIC_REALTIME_URL,
});
