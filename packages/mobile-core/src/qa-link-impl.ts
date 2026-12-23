// R60: the QA test link, wired to the app (session, bag, offline, router). Loaded only by qa-link.ts, only in qa and
// local builds; a production bundle never contains this file. Never logs a token.
import { useEffect } from "react";
import { Linking } from "react-native";

import { forceOffline } from "./reach";
import { runQaLink } from "./qa-link-core";
import { forceCountry, useSession } from "./session";

export interface QaLinkOptions {
  routes: Record<string, string>;
  /** expo-router's router.replace. */
  navigate: (route: string) => void;
  /** The customer app fills its bag from a menu; the others pass nothing. */
  fillBag?: (restaurantId: string, itemIds: string[]) => Promise<void>;
}

export function useQaLink(opts: QaLinkOptions): void {
  const status = useSession((s) => s.status);
  const ready = status !== "loading";
  useEffect(() => {
    if (!ready) return; // the start-up session check must finish first, or it could overwrite the link's session
    const handle = (url: string | null | undefined) => {
      if (!url) return;
      void runQaLink(url, process.env.EXPO_PUBLIC_APP_ENV, {
        routes: opts.routes,
        setCountry: forceCountry,
        adopt: (t) => useSession.getState().adopt(t),
        fillBag: opts.fillBag ?? (async () => undefined),
        setOffline: forceOffline,
        navigate: opts.navigate,
      }).catch(() => undefined);
    };
    void Linking.getInitialURL().then(handle, () => undefined);
    const sub = Linking.addEventListener("url", (e) => handle(e.url));
    return () => sub.remove();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);
}
