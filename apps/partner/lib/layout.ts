// Phones upright, tablets either way (lib/formFactor.ts): the orientation lock the
// app sets at start, and the one breakpoint hook every screen reads.
import { useEffect, useState } from "react";
import { Dimensions, Keyboard, Platform, useWindowDimensions } from "react-native";

import { isNarrow, isPortrait, lockFor } from "./formFactor";

type ScreenOrientationModule = typeof import("expo-screen-orientation");

/** R49 (the R48 rehearsal's S6/S19): how tall the on-screen keyboard is now (0 when hidden). A Modal on Android
 *  doesn't resize for the keyboard, so a sheet subtracts this to keep its Save above it in landscape. */
export function useKeyboardHeight(): number {
  const [h, setH] = useState(0);
  useEffect(() => {
    const show = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow", (e) => setH(e.endCoordinates.height));
    const hide = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide", () => setH(0));
    return () => {
      show.remove();
      hide.remove();
    };
  }, []);
  return h;
}

/** The native module, or null on an APK built before it was added (that build's manifest still says landscape). */
function screenOrientation(): ScreenOrientationModule | null {
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    return require("expo-screen-orientation") as ScreenOrientationModule;
  } catch {
    return null;
  }
}

/**
 * Sets the orientation once at start: a phone locks upright; a tablet turns freely
 * (R27: portrait or landscape, every screen lays out for both). app.json's orientation is
 * "default", so the manifest allows both and this decides, from the whole screen.
 */
export function useOrientationLock() {
  useEffect(() => {
    if (Platform.OS === "web") return;
    const ScreenOrientation = screenOrientation();
    if (!ScreenOrientation) return;
    const lock = lockFor(Dimensions.get("screen")) === "portrait"
      ? ScreenOrientation.OrientationLock.PORTRAIT_UP
      : ScreenOrientation.OrientationLock.DEFAULT;
    // A failed lock leaves the device free to rotate: every screen still lays out by width.
    ScreenOrientation.lockAsync(lock).catch(() => undefined);
  }, []);
}

/**
 * The layout: `narrow` (under 600 dp wide) is the phone layout (one column, list
 * then detail, a bottom tab bar); otherwise the tablet board. `portrait` (taller than
 * wide): a tablet upright, where the board's columns become tabs and panels stack.
 */
export function useLayout() {
  const { width, height } = useWindowDimensions();
  return { width, height, narrow: isNarrow({ width, height }), portrait: isPortrait({ width, height }) };
}
