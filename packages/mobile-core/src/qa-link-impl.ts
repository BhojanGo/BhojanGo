// R60: the QA test link, wired to the app (session, bag, offline, router). Loaded only by qa-link.ts, only in qa and
// local builds; a production bundle never contains this file. Never logs a token.
import { useEffect, useRef, useState } from "react";
import { Linking } from "react-native";

import { useBag } from "./bag";
import { useLocaleStore } from "./i18n";
import { forceOffline } from "./reach";
import { runQaLink } from "./qa-link-core";
import { useSession } from "./session";
import { walkLog } from "./walk-log";

export interface QaLinkOptions {
  routes: Record<string, string>;
  /** expo-router's router.replace. */
  navigate: (route: string) => void;
  /** The customer app fills its bag from a menu; the others pass nothing. */
  fillBag?: (restaurantId: string, itemIds: string[]) => Promise<void>;
  /** The partner app: the kitchen a link names (R61). */
  chooseKitchen?: (restaurantId: string) => Promise<void>;
}

export function useQaLink(opts: QaLinkOptions): void {
  const status = useSession((s) => s.status);
  const ready = status !== "loading";
  // R64: the link is heard from the first render and kept until the start-up session check ends. On iOS a link that came while
  // the app was still loading (a warm open right after launch) was lost: the listener only started once the session was ready.
  const pending = useRef<string | null>(null);
  const [heard, setHeard] = useState(0);
  useEffect(() => {
    const keep = (u: string | null | undefined) => {
      if (!u) return;
      pending.current = u;
      setHeard((n) => n + 1);
    };
    void Linking.getInitialURL().then(keep, () => undefined);
    const sub = Linking.addEventListener("url", (e) => keep(e.url));
    return () => sub.remove();
  }, []);
  useEffect(() => {
    const link = pending.current;
    if (!ready || !link) return; // the start-up session check must finish first, or it could overwrite the link's session
    pending.current = null;
    const handle = (url: string) => {
      // R64: what the link did, for the screen walk's log (qa and local builds only; never the token)
      walkLog(`[qa-link] heard ${url.replace(/([?&](token|refresh)=)[^&]*/g, "$1-").slice(0, 120)}`);
      void runQaLink(url, process.env.EXPO_PUBLIC_APP_ENV, {
        routes: opts.routes,
        // R61: a link with a session stores it with the link's country as its market (the fixture's server); one without picks the
        // sign-in screen's country. The address country follows (a fixture customer has no saved address before the home loads).
        setCountry: (c) => { useSession.getState().pickCountry(c); useLocaleStore.getState().setAddressCountry(c); },
        adopt: async (t, c) => {
          if (c) useLocaleStore.getState().setAddressCountry(c);
          await useSession.getState().adopt(t, c);
        },
        fillBag: opts.fillBag ?? (async () => undefined),
        chooseKitchen: opts.chooseKitchen,
        setTip: (n) => useBag.getState().setTip(n),
        setOffline: forceOffline,
        navigate: (route) => { walkLog(`[qa-link] navigate ${route} (${useSession.getState().status})`); opts.navigate(route); },
      }).then((ok) => walkLog(`[qa-link] done ${ok}`), (e: unknown) => walkLog(`[qa-link] failed ${String(e).slice(0, 120)}`));
    };
    handle(link);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, heard]);
}
