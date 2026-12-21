// R58: with the keyboard up, bring a sign-in sheet's end (the field AND the Send code button) above it. The app root
// pads itself for the keyboard a moment after it opens (WithKeyboardInset), so scroll again when the scroll view's
// height settles. Use: <ScrollView ref={ref} onLayout={toEnd} ...>. With `to: "field"` it scrolls the focused field to
// the top instead (a tall form with a pinned header: the end would push the field out of view).
import { useEffect, useRef, type ComponentRef } from "react";
import { Keyboard, TextInput, type ScrollView } from "react-native";

export function useScrollToEndOnKeyboard(to: "end" | "field" = "end") {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const keyboardUp = useRef(false);
  const toEnd = () => {
    if (!keyboardUp.current) return;
    const scroller = ref.current;
    if (to === "end" || !scroller) { scroller?.scrollToEnd({ animated: false }); return; }
    const field = TextInput.State.currentlyFocusedInput();
    const inner = scroller.getInnerViewRef();
    if (!field || !inner) { scroller.scrollToEnd({ animated: false }); return; }
    field.measureLayout(inner as never, (_x, y) => scroller.scrollTo({ y: Math.max(0, y - 24), animated: false }), () => undefined);
  };
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const show = Keyboard.addListener("keyboardDidShow", () => { keyboardUp.current = true; timer = setTimeout(toEnd, 250); });
    const hide = Keyboard.addListener("keyboardDidHide", () => { keyboardUp.current = false; });
    return () => { show.remove(); hide.remove(); if (timer) clearTimeout(timer); };
  }, []);
  return { ref, toEnd };
}
