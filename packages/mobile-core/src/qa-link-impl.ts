// R60: the QA test link, wired to the app (session, bag, offline, router). Loaded only by qa-link.ts, only in qa and
// local builds; a production bundle never contains this file. Never logs a token.
import { useEffect } from "react";
import { Linking } from "react-native";

import { useBag } from "./bag";
import { useLocaleStore } from "./i18n";
import { forceOffline } from "./reach";
import { runQaLink } from "./qa-link-core";
import { useSession } from "./session";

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
  useEffect(() => {
    if (!ready) return; // the start-up session check must finish first, or it could overwrite the link's session
    const handle = (url: string | null | undefined) => {
      if (!url) return;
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
        navigate: opts.navigate,
      }).catch(() => undefined);
    };
    void Linking.getInitialURL().then(handle, () => undefined);
    const sub = Linking.addEventListener("url", (e) => handle(e.url));
    return () => sub.remove();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);
}
