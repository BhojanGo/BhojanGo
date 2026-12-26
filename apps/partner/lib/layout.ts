// Phones upright, tablets either way (lib/formFactor.ts): the orientation lock the
// app sets at start, and the one breakpoint hook every screen reads.
import { useEffect, useState } from "react";
import { size, useScreenLayout, type WindowClass } from "@bhojango/mobile-core";
import { Keyboard, Platform } from "react-native";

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
 * R66: the layout is the shared window class (@bhojango/mobile-core useScreenLayout), no breakpoints of its own:
 *   compact (< 600 dp)   `narrow`: the phone (one column, a bottom tab bar, the board's columns as tabs)
 *   medium (600-839 dp)  a tablet upright or a foldable: the tab bar and tabbed board with wider cards, two-column panels
 *   expanded (>= 840 dp) `expanded`: the board's three columns, the side rail, list + detail panes
 * `roomy` is an expanded window with room for the long button labels; `portrait` is taller than wide.
 */
export function useLayout(): { width: number; height: number; cls: WindowClass; narrow: boolean; medium: boolean; expanded: boolean; roomy: boolean; portrait: boolean } {
  const { width, height, cls, compact, expanded, portrait } = useScreenLayout();
  return { width, height, cls, narrow: compact, medium: cls === "medium", expanded, roomy: width >= size.form * 2, portrait };
}
