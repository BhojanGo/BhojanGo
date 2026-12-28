import {
  color, FontAudit, fontAuditEnabled, I18nProvider, UnreachableScreen, useBrandFonts, useQaLink, useKnownCountry, usePushRegistration, useSession, WithKeyboardInset, WithTestBanner, type PushChannel, bootLog, useBootSplash,
} from "@bhojango/mobile-core";
import Constants from "expo-constants";
import * as Sentry from "@sentry/react-native";
import * as Notifications from "expo-notifications";
import { Stack, useRouter, usePathname } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { useEffect } from "react";

import { QA_ROUTES } from "../lib/qa-routes";

import { useTabletAwake } from "../lib/awake";
import { useBoard, useBoardLoop } from "../lib/board";
import { chooseKitchenById, useKitchen } from "../lib/data";
import { useOrientationLock } from "../lib/layout";
import { WithOfflineBanner } from "../lib/offline";

bootLog("js", "root layout loaded");
void SplashScreen.preventAutoHideAsync();

// R27: a push that arrives while the app is open still shows and sounds (a new order: the board
// rings too; if the board ever falls behind, this is the alert that still gets through).
Notifications.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false }),
});

// R71: "new_orders_alarm" replaces "new_orders" (Android channels are fixed once made): same sound, but on
// the alarm stream, so a new order is loud with the media volume down. Not set to bypass Do Not Disturb:
// the restaurant allows BhojanGo (or this channel) as a DND exception in Android settings if it wants.
const NEW_ORDER_CHANNELS: PushChannel[] = [{ id: "new_orders_alarm", name: "New orders", sound: "new_order.wav", max: true, alarm: true, deleteOld: ["new_orders"] }];

// Error reports to Sentry (R19, the free plan), only when the build sets EXPO_PUBLIC_SENTRY_DSN
// (without it: no init, no network).
if (process.env.EXPO_PUBLIC_SENTRY_DSN) {
  Sentry.init({ dsn: process.env.EXPO_PUBLIC_SENTRY_DSN, environment: process.env.EXPO_PUBLIC_APP_ENV || "development", tracesSampleRate: 0 });
}

export default function RootLayout() {
  useOrientationLock(); // phones upright, tablets sideways (lib/formFactor.ts)
  const fontsReady = useBrandFonts();
  // R60: QA test links (qa and local builds only; in production this does nothing)
  const router = useRouter();
  useQaLink({ routes: QA_ROUTES, chooseKitchen: chooseKitchenById, navigate: (r) => void setTimeout(() => router.replace(r as never), 600) });
  const status = useSession((s) => s.status);
  // A kitchen tablet stays on while signed in: new orders must never wait for the screen (R28: lib/awake.ts).
  useTabletAwake(status === "signed-in");
  const initialize = useSession((s) => s.initialize);
  const failure = useSession((s) => s.failure);
  // R19: after sign-in. R27: new orders ring on their own channel with the tablet's sound (the
  // worker's partner_new_order push: channel "new_orders_alarm", new_order.wav, bundled by app.json).
  usePushRegistration(Notifications, Constants.expoConfig?.extra?.eas?.projectId, NEW_ORDER_CHANNELS);
  // R20: the languages are the kitchen's country's (Markets locales): the kitchen's country once it
  // has loaded, else the account's; signed out, the phone's region (I18nProvider rule "partner").
  const accountCountry = useSession((s) => s.user?.country);
  const kitchenCountry = useKitchen((s) => s.kitchen?.country);
  useKnownCountry(accountCountry ? kitchenCountry || accountCountry : null);
  // R27: the board runs here, under every screen (Account included), so the tablet keeps hearing
  // new orders, ringing, and saying so when it can't, wherever the person is in the app.
  const kitchen = useKitchen((s) => s.kitchen);
  const watching = status === "signed-in" && kitchen?.status === "active";
  useBoardLoop(watching ? kitchen.id : undefined);
  // R27: a new-order push while the app is open: the board refreshes at once (it may be ahead of the poll).
  useEffect(() => {
    if (!watching) return;
    const id = kitchen.id;
    const sub = Notifications.addNotificationReceivedListener(() => void useBoard.getState().refresh(id));
    return () => sub.remove();
  }, [watching, kitchen?.id]);

  useEffect(() => {
    void initialize();
  }, [initialize]);

  // R62: the splash hides once the fonts and the session check are done, each capped (useBootSplash, [boot] log)
  const ready = useBootSplash(SplashScreen, fontsReady, status);
  if (!ready) return null;

  return (
    <I18nProvider rule="partner">
      <StatusBar style="dark" />
      {fontAuditEnabled ? <FontAudit usePathname={usePathname} /> : null}
      <WithTestBanner>
<WithKeyboardInset>
        {/* Signed in, but the API didn't answer at start: say so, Retry (the person stays signed in). */}
        {status === "unreachable" ? <UnreachableScreen error={failure} onRetry={initialize} /> : (
          <WithOfflineBanner watching={watching}>
            <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: color.porcelain } }} />
          </WithOfflineBanner>
        )}
</WithKeyboardInset>
      </WithTestBanner>
    </I18nProvider>
  );
}
