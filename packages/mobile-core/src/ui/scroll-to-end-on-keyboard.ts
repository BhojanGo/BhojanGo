// R58: with the keyboard up, bring a sign-in sheet's end (the field AND the Send code button) above it. The app root
// pads itself for the keyboard a moment after it opens (WithKeyboardInset), so scroll again when the scroll view's
// height settles. Use: <ScrollView ref={ref} onLayout={toEnd} ...>. With `to: "field"` it scrolls the focused field to
// the top instead (a tall form with a pinned header: the end would push the field out of view).
import { useEffect, useRef, useState, type ComponentRef } from "react";
import { Keyboard, TextInput, useWindowDimensions, type ScrollView } from "react-native";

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

// R59G: a code screen on a short phone or a big text size: with the keyboard up the six boxes (and the "Sent by SMS to" line
// above them) must stay in view. Put `onLayout={onAnchorLayout}` on the view that holds that line (a direct child of the
// ScrollView's content), `ref` and `onLayout={toAnchor}` on the ScrollView: with the keyboard up it scrolls so the anchor is at
// the top (the heading above may scroll away; a scroll view that already fits everything does not move). `compact` is true when
// the keyboard is up on a short window or at a big text size: the pinned button bar is left out then (the code sends itself on
// the sixth digit; the bar is back when the keyboard closes), because the bar plus the keyboard leave the boxes no room.
export function useScrollToAnchorOnKeyboard() {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const keyboardUp = useRef(false);
  const anchorY = useRef(0);
  const [up, setUp] = useState(false);
  const { height, fontScale } = useWindowDimensions();
  const toAnchor = () => { if (keyboardUp.current) ref.current?.scrollTo({ y: Math.max(0, anchorY.current - 8), animated: false }); };
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const show = Keyboard.addListener("keyboardDidShow", () => { keyboardUp.current = true; setUp(true); timer = setTimeout(toAnchor, 300); });
    const hide = Keyboard.addListener("keyboardDidHide", () => { keyboardUp.current = false; setUp(false); });
    return () => { show.remove(); hide.remove(); if (timer) clearTimeout(timer); };
  }, []);
  const compact = up && (height < 700 || fontScale > 1.3);
  return { ref, toAnchor, compact, onAnchorLayout: (e: { nativeEvent: { layout: { y: number } } }) => { anchorY.current = e.nativeEvent.layout.y; toAnchor(); } };
}
