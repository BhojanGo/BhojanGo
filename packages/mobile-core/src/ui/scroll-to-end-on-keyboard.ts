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

// R59G: a code screen on a short phone or a big text size: with the keyboard up the six boxes must stay in view (they were
// scrolled out of sight under the keyboard). Put `onLayout={onAnchorLayout}` on the boxes (a direct child of the ScrollView's
// content), `ref` and `onLayout={onScrollLayout}` on the ScrollView: with the keyboard up it scrolls just far enough that the
// bottom of the boxes is in view (the heading and the "Sent by SMS" line stay in view as long as they fit; a scroll view that
// already fits everything does not move). `compact` is true when the keyboard is up on a short window or at a big text size:
// the pinned button bar is left out then (the code sends itself on the sixth digit; the bar is back when the keyboard
// closes), because the bar plus the keyboard leave the boxes no room.
export function useScrollToAnchorOnKeyboard() {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const anchorBottom = useRef(0);
  const viewport = useRef(0);
  const keepTop = useRef(Number.POSITIVE_INFINITY); // R62: never scroll past the top of this (the "Sent to" line was cut at 2.0)
  const [up, setUp] = useState(() => Keyboard.isVisible()); // the keyboard may already be up (autoFocus) before the listener exists
  const { height, fontScale } = useWindowDimensions();
  const toAnchor = () => {
    if (Keyboard.isVisible() && viewport.current > 0) ref.current?.scrollTo({ y: Math.max(0, Math.min(anchorBottom.current + 16 - viewport.current, keepTop.current)), animated: false });
  };
  useEffect(() => {
    // again after a moment: the focused (hidden) input makes Android scroll the view itself, and the layout changes when the bar goes
    const timers: ReturnType<typeof setTimeout>[] = [];
    const again = () => { for (const ms of [300, 800, 1600]) timers.push(setTimeout(toAnchor, ms)); };
    const show = Keyboard.addListener("keyboardDidShow", () => { setUp(true); again(); });
    const hide = Keyboard.addListener("keyboardDidHide", () => { setUp(false); });
    if (Keyboard.isVisible()) again();
    return () => { show.remove(); hide.remove(); timers.forEach(clearTimeout); };
  }, []);
  const compact = up && (height < 700 || fontScale > 1.3);
  return {
    ref, compact, toAnchor,
    onAnchorLayout: (e: { nativeEvent: { layout: { y: number; height: number } } }) => { anchorBottom.current = e.nativeEvent.layout.y + e.nativeEvent.layout.height; toAnchor(); },
    /** R62: the context that must stay whole above the anchor (where the code was sent): the scroll stops at its top. */
    onKeepLayout: (e: { nativeEvent: { layout: { y: number } } }) => { keepTop.current = e.nativeEvent.layout.y; toAnchor(); },
    onScrollLayout: (e: { nativeEvent: { layout: { height: number } } }) => { viewport.current = e.nativeEvent.layout.height; toAnchor(); },
  };
}
