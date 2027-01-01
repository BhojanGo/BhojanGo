// R66 (from the partner app, R27): phones upright, tablets and open foldables either way. app.json's orientation is
// "default" in all three apps, so the manifest allows both and this decides once at start, from the whole screen:
// a screen whose shorter side is under 600 dp (a phone) locks upright; anything larger turns freely and every
// screen lays out by its window class (./layout: useWindowClass).
import { useEffect } from "react";
import { Dimensions, Platform, type ScaledSize } from "react-native";

type ScreenOrientationModule = typeof import("expo-screen-orientation");

/** Android's line between phones and tablets: the shorter side of the whole screen under 600 dp is a phone. */
export const PHONE_MAX_DP = 600;

/** "portrait" for a phone, "free" for a tablet or an open foldable (the whole screen: split screen never makes a tablet a phone). */
export function lockFor(screen: { width: number; height: number }): "portrait" | "free" {
  return Math.min(screen.width, screen.height) < PHONE_MAX_DP ? "portrait" : "free";
}

/** The native module, or null on a build made before it was added (that build's manifest decides). */
function screenOrientation(): ScreenOrientationModule | null {
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    return require("expo-screen-orientation") as ScreenOrientationModule;
  } catch {
    return null;
  }
}

/** Each app's root layout calls it once. A failed lock leaves the device free to turn: every screen still lays out by width.
 *  R85: decided again whenever the screen's size changes (the display size or density changed while the app ran): decided only at
 *  start, a 7" tablet whose app started on the way to its size stayed locked upright as a phone. */
export function useOrientationLock(): void {
  useEffect(() => {
    if (Platform.OS === "web") return;
    const so = screenOrientation();
    if (!so) return;
    let last: "portrait" | "free" | null = null;
    const apply = (screen: { width: number; height: number }) => {
      const want = lockFor(screen);
      if (want === last) return;
      last = want;
      so.lockAsync(want === "portrait" ? so.OrientationLock.PORTRAIT_UP : so.OrientationLock.DEFAULT).catch(() => undefined);
    };
    apply(Dimensions.get("screen"));
    const sub = Dimensions.addEventListener("change", ({ screen }: { screen: ScaledSize }) => apply(screen));
    return () => sub.remove();
  }, []);
}
