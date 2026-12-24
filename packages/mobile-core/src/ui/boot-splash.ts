// R62: the splash of the three apps, one rule: it stays until the brand fonts (or their FONT_WAIT_MS fallback) and the
// start-up session check (or its BOOT_WAIT_MS cap, session-core) are done, then hides; every step goes to the [boot] log.
import { useEffect } from "react";

import { bootLog, bootReason } from "../boot";

/** expo-splash-screen's hide (each app passes its import: mobile-core doesn't depend on the module). */
export interface SplashModule {
  hideAsync(): Promise<void>;
}

// A JavaScript error during start-up goes to the [boot] log too (then on to React Native's own handler).
type Handler = (error: unknown, fatal?: boolean) => void;
const errorUtils = (globalThis as { ErrorUtils?: { getGlobalHandler(): Handler; setGlobalHandler(h: Handler): void } }).ErrorUtils;
if (errorUtils) {
  const previous = errorUtils.getGlobalHandler();
  errorUtils.setGlobalHandler((error, fatal) => {
    bootLog("error", `${fatal ? "fatal " : ""}${bootReason(error)}`);
    previous(error, fatal);
  });
}

/** True once the app may draw (the root layout renders nothing before); hides the splash then. */
export function useBootSplash(splash: SplashModule, fontsReady: boolean, status: string): boolean {
  const ready = fontsReady && status !== "loading";
  useEffect(() => {
    bootLog("layout", "mounted");
  }, []);
  useEffect(() => {
    bootLog("waiting", `fonts ${fontsReady ? "ready" : "loading"}, session ${status}`);
  }, [fontsReady, status]);
  useEffect(() => {
    if (!ready) return;
    bootLog("splash", "hide");
    Promise.resolve()
      .then(() => splash.hideAsync())
      .then(
        () => requestAnimationFrame(() => bootLog("splash", "hidden, next frame")),
        (e: unknown) => bootLog("splash", `hide failed ${bootReason(e)}`),
      );
  }, [ready, splash]);
  return ready;
}
