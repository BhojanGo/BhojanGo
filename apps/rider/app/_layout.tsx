import {
  FontAudit, fontAuditEnabled, type PushChannel, I18nProvider, UnreachableScreen, useBrandFonts, useQaLink, useKnownCountry, usePushRegistration, useSession, WithKeyboardInset, WithTestBanner, bootLog, useBootSplash,
  useOrientationLock,
} from "@bhojango/mobile-core";
import Constants from "expo-constants";
import * as Sentry from "@sentry/react-native";
import * as Notifications from "expo-notifications";
import { Stack, useRouter, usePathname } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { useEffect } from "react";

import { QA_ROUTES } from "../lib/qa-routes";

import { offerAlertOrder, stopTracking } from "../lib/location"; // also defines the background location task at start-up
import { night } from "../lib/theme";

bootLog("js", "root layout loaded");
void SplashScreen.preventAutoHideAsync();

// The "offers" channel (the one lib/location.ts uses for delivery offers) exists from sign-in, not only after Go online.
const OFFER_CHANNELS: PushChannel[] = [{ id: "offers", name: "New deliveries", sound: "default", max: true, vibrationPattern: [0, 400, 200, 400] }];

// Error reports to Sentry (R19, the free plan), only when the build sets EXPO_PUBLIC_SENTRY_DSN
// (without it: no init, no network).
if (process.env.EXPO_PUBLIC_SENTRY_DSN) {
  Sentry.init({ dsn: process.env.EXPO_PUBLIC_SENTRY_DSN, environment: process.env.EXPO_PUBLIC_APP_ENV || "development", tracesSampleRate: 0 });
}

Notifications.setNotificationHandler({
  // R70: an offer's push while the app is open only sounds (the sheet vibrates, without a sound): the offer sheet shows it,
  // so no banner over the map and nothing left in the tray.
  handleNotification: async (n) => offerAlertOrder(n) !== undefined
    ? { shouldShowBanner: false, shouldShowList: false, shouldPlaySound: true, shouldSetBadge: false }
    : { shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false },
});

export default function RootLayout() {
  const fontsReady = useBrandFonts();
  useOrientationLock(); // R66: phones upright, tablets and open foldables either way (two panes on their side)
  // R60: QA test links (qa and local builds only; in production this does nothing)
  const router = useRouter();
  useQaLink({ routes: QA_ROUTES, navigate: (r) => void setTimeout(() => router.replace(r as never), 600) });
  const status = useSession((s) => s.status);
  const initialize = useSession((s) => s.initialize);
  const failure = useSession((s) => s.failure);
  usePushRegistration(Notifications, Constants.expoConfig?.extra?.eas?.projectId, OFFER_CHANNELS); // R19: after sign-in
  // The delivery partner's account country (Markets): its languages (R20: I18nProvider rule "partner";
  // signed out, the phone's region, else the first live country).
  useKnownCountry(useSession((s) => s.user?.country));

  useEffect(() => {
    void initialize();
  }, [initialize]);

  // Signed out (here, or everywhere from another phone: the API then refuses this
  // phone's token): this phone stops sharing its location.
  useEffect(() => {
    if (status === "signed-out") void stopTracking();
  }, [status]);

  // R62: the splash hides once the fonts and the session check are done, each capped (useBootSplash, [boot] log)
  const ready = useBootSplash(SplashScreen, fontsReady, status);
  if (!ready) return null;

  return (
    <I18nProvider rule="partner">
      <StatusBar style="light" />
      {fontAuditEnabled ? <FontAudit usePathname={usePathname} /> : null}
      <WithTestBanner tone="dark">
<WithKeyboardInset>
        {/* Signed in, but the API didn't answer at start: say so, Retry (the person stays signed in). */}
        {status === "unreachable" ? <UnreachableScreen error={failure} onRetry={initialize} tone="dark" /> : (
          <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: night.ground } }}>
            <Stack.Screen name="sos" options={{ presentation: "modal" }} />
            <Stack.Screen name="document" options={{ presentation: "modal" }} />
          </Stack>
        )}
</WithKeyboardInset>
      </WithTestBanner>
    </I18nProvider>
  );
}
