// R58: on Android the soft keyboard covered the focused field and the primary button (sign-in, code, name,
// report, address on a Pixel 7: the app draws edge to edge, so the window is no longer resized for the keyboard
// and KeyboardAvoidingView does nothing without behavior). This pads the app's root by the part of it the
// keyboard covers, so every screen's flex layout and ScrollView shrinks above the keyboard and Android scrolls
// the focused field into view. Where the system already resizes the window the overlap measures 0 and nothing is
// added; iOS keeps its own behaviour (this is a plain View there).
import { useEffect, useRef, useState, type ComponentRef, type ReactNode } from "react";
import { Keyboard, Platform, View } from "react-native";

import { keyboardOverlap } from "./keyboard-overlap";

export function WithKeyboardInset({ children }: { children: ReactNode }) {
  const box = useRef<ComponentRef<typeof View>>(null);
  const [inset, setInset] = useState(0);
  useEffect(() => {
    if (Platform.OS !== "android") return undefined;
    const show = Keyboard.addListener("keyboardDidShow", (e) => {
      box.current?.measureInWindow((_x, y, _w, h) => setInset(keyboardOverlap(y, h, e.endCoordinates.screenY)));
    });
    const hide = Keyboard.addListener("keyboardDidHide", () => setInset(0));
    return () => { show.remove(); hide.remove(); };
  }, []);
  return <View ref={box} collapsable={false} style={{ flex: 1, paddingBottom: inset }}>{children}</View>;
}

/**
 * True while the soft keyboard is open. A tab bar (or the partner's bottom rail) hides while it is: the root is padded
 * by the keyboard (WithKeyboardInset), so a bar pinned to the bottom would sit right above the keyboard, over the
 * field being typed in.
 */
export function useKeyboardOpen(): boolean {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const show = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow", () => setOpen(true));
    const hide = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide", () => setOpen(false));
    return () => { show.remove(); hide.remove(); };
  }, []);
  return open;
}
