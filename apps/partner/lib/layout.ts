// Phones upright, tablets either way (lib/formFactor.ts): the orientation lock the
// app sets at start, and the one breakpoint hook every screen reads.
import { useEffect, useState } from "react";
import { Keyboard, Platform, useWindowDimensions } from "react-native";

import { isNarrow, isPortrait } from "./formFactor";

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

/** R66: the lock is shared by the three apps (@bhojango/mobile-core useOrientationLock: phones upright, tablets free). */
export { useOrientationLock } from "@bhojango/mobile-core";

/**
 * The layout: `narrow` (under 600 dp wide) is the phone layout (one column, list
 * then detail, a bottom tab bar); otherwise the tablet board. `portrait` (taller than
 * wide): a tablet upright, where the board's columns become tabs and panels stack.
 */
export function useLayout() {
  const { width, height } = useWindowDimensions();
  return { width, height, narrow: isNarrow({ width, height }), portrait: isPortrait({ width, height }) };
}
