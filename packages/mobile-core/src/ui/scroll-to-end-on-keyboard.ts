// R58: with the keyboard up, bring a sign-in sheet's end (the field AND the Send code button) above it. The app root
// pads itself for the keyboard a moment after it opens (WithKeyboardInset), so scroll again when the scroll view's
// height settles. Use: <ScrollView ref={ref} onLayout={toEnd} ...>. With `to: "field"` it scrolls the focused field to
// the top instead (a tall form with a pinned header: the end would push the field out of view).
import { useEffect, useRef, useState, type ComponentRef, type RefObject } from "react";
import { Keyboard, Platform, TextInput, useWindowDimensions, type ScrollView, type View } from "react-native";

import { scrollForAnchor } from "./keyboard-anchor";

export function useScrollToEndOnKeyboard(to: "end" | "field" = "end"): {
  ref: RefObject<ComponentRef<typeof ScrollView> | null>; toEnd: (e?: { nativeEvent: { layout: { height: number } } }) => void;
  blockRef: RefObject<ViewRef | null>; tail: number;
} {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  /** R81: with `to: "field"`, a block holding the field and its heading: the scroll stops at its top (to the field itself it
   * left the heading above it half under the screen's header: the country heading over the city search on a Moto at text 1.3). */
  const blockRef = useRef<ViewRef>(null);
  const keyboardUp = useRef(false);
  const viewport = useRef(0);
  /** R83: with `to: "field"`, empty room the screen puts after its content while the keyboard is up (one scroll view's height),
   * so the scroll can always reach the block's top. A short list (two cities) ended first: the scroll stopped at the content's
   * end, with the button above the block half under the header (Moto g31, v9). */
  const [tail, setTail] = useState(0);
  const toEnd = (e?: { nativeEvent: { layout: { height: number } } }) => {
    if (e) viewport.current = e.nativeEvent.layout.height;
    if (!keyboardUp.current) return;
    const scroller = ref.current;
    if (to === "end" || !scroller) { scroller?.scrollToEnd({ animated: false }); return; }
    const field = TextInput.State.currentlyFocusedInput();
    const inner = scroller.getInnerViewRef();
    if (!field || !inner) { scroller.scrollToEnd({ animated: false }); return; }
    const block = blockRef.current as unknown as Measurable | null;
    if (block) { block.measureLayout(inner as never, (_x, y) => scroller.scrollTo({ y: Math.max(0, y - 8), animated: false }), () => undefined); return; }
    field.measureLayout(inner as never, (_x, y) => scroller.scrollTo({ y: Math.max(0, y - 24), animated: false }), () => undefined);
  };
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const show = Keyboard.addListener("keyboardDidShow", () => {
      keyboardUp.current = true;
      if (to === "field") setTail(Math.max(viewport.current, 1));
      timer = setTimeout(() => toEnd(), 250);
    });
    const hide = Keyboard.addListener("keyboardDidHide", () => { keyboardUp.current = false; setTail(0); });
    return () => { show.remove(); hide.remove(); if (timer) clearTimeout(timer); };
  }, []);
  return { ref, toEnd, blockRef, tail };
}

// R59G: a code or sign-in screen on a short phone or a big text size: with the keyboard up the input must stay in view.
// R64 (the rule): the input block (the field(s) and the submit button in the page) ALWAYS ends above the keyboard. The
// scroll goes just far enough for that, and where there is room it stops at the top of a whole block (the title, the
// "Sent to" line: keepRef on each) so no line is cut in half; when there is no room the title scrolls away, the input
// never does (R63 let the title's top cap the scroll and the boxes stayed under the keyboard on a small phone at 2.0).
// Every box is measured against the scroll content (nesting doesn't matter), and the part of the scroll view the keyboard
// covers is taken off on iOS (Android's root already pads itself for the keyboard; an iOS screen may only pad its content).
// Use: `ref` and `onLayout={onScrollLayout}` on the ScrollView; `anchorRef` + `onLayout={relayout}` on the input block;
// `submitRef` on a submit button inside the page (compact); `keepRef("title")` on whole blocks above it. With no input block
// (or one taller than the window) the focused field is the block. `compact`: the keyboard is up on a short window or at a
// big text size; a screen then shows its submit button in the page under the input instead of in a pinned bar.
type Box = { y: number; h: number };
type Measurable = { measureLayout: (to: never, ok: (x: number, y: number, w: number, h: number) => void, fail: () => void) => void };

type ViewRef = ComponentRef<typeof View>;
export interface KeyboardAnchor {
  ref: RefObject<ComponentRef<typeof ScrollView> | null>;
  compact: boolean;
  relayout: () => void;
  anchorRef: RefObject<ViewRef | null>;
  submitRef: RefObject<ViewRef | null>;
  keepRef: (key: string) => (node: ViewRef | null) => void;
  onScrollLayout: (e: { nativeEvent: { layout: { height: number } } }) => void;
}

export function useScrollToAnchorOnKeyboard(): KeyboardAnchor {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const anchorRef = useRef<ComponentRef<typeof View>>(null);
  const submitRef = useRef<ComponentRef<typeof View>>(null);
  const keeps = useRef<Record<string, ComponentRef<typeof View> | null>>({});
  const viewport = useRef(0);
  const closedAt = useRef(0);
  const [up, setUp] = useState(() => Keyboard.isVisible()); // the keyboard may already be up (autoFocus) before the listener exists
  const [keyboardHeight, setKeyboardHeight] = useState(() => Keyboard.metrics()?.height ?? 0);
  const { height, fontScale } = useWindowDimensions();
  // R81: `closed`: the keyboard just went down: the same rule over the whole window, so the form doesn't stay where the keyboard
  // left it (with the heading half under the top bar)
  const toAnchor = async (closed = false) => {
    const scroller = ref.current;
    const inner = scroller?.getInnerViewRef();
    if ((!closed && !Keyboard.isVisible()) || !scroller || !inner || viewport.current <= 0) return;
    const measure = (node: unknown) => new Promise<Box | null>((done) => {
      if (!node) return done(null);
      (node as Measurable).measureLayout(inner as never, (_x, y, _w, h) => done({ y, h }), () => done(null));
    });
    const seen = await new Promise<number>((done) => {
      const kb = Keyboard.metrics();
      if (closed || Platform.OS !== "ios" || !kb) return done(viewport.current);
      (scroller as unknown as { measureInWindow: (cb: (x: number, y: number, w: number, h: number) => void) => void })
        .measureInWindow((_x, y, _w, h) => done(Math.max(0, Math.min(h, kb.screenY - y))));
    });
    let block = await measure(anchorRef.current);
    const submit = await measure(submitRef.current);
    if (submit && block) block = { y: block.y, h: Math.max(block.y + block.h, submit.y + submit.h) - block.y };
    if (!block || block.h > seen - 24) block = (await measure(TextInput.State.currentlyFocusedInput())) ?? block;
    if (!block) return;
    const kept = (await Promise.all(Object.values(keeps.current).map(measure))).filter((b): b is Box => !!b);
    scroller.scrollTo({ y: scrollForAnchor(block.y, block.y + block.h, seen, kept), animated: false });
  };
  const relayout = () => { void toAnchor(); };
  useEffect(() => {
    // again after a moment: the focused input makes the system scroll the view itself, and the layout changes when a bar goes
    const timers: ReturnType<typeof setTimeout>[] = [];
    const again = () => { for (const ms of [300, 800, 1600]) timers.push(setTimeout(relayout, ms)); };
    const show = Keyboard.addListener("keyboardDidShow", (e) => { setUp(true); setKeyboardHeight(e.endCoordinates.height); again(); });
    const hide = Keyboard.addListener("keyboardDidHide", () => {
      setUp(false);
      closedAt.current = Date.now();
      timers.forEach(clearTimeout);
      for (const ms of [300, 800]) timers.push(setTimeout(() => { if (!Keyboard.isVisible()) void toAnchor(true); }, ms)); // after the window grows back
    });
    if (Keyboard.isVisible()) again();
    return () => { show.remove(); hide.remove(); timers.forEach(clearTimeout); };
  }, []);
  // R66: or little room is left above the keyboard (a tablet on its side: half its height goes to the keyboard, and at text 1.3
  // the title and the footer's Verify left the code boxes no room)
  const compact = up && (height < 700 || fontScale > 1.3 || height - keyboardHeight < 480);
  return {
    ref, compact, relayout, anchorRef, submitRef,
    /** A whole block above the input (the title, the "Sent to" line): the scroll stops at its top when the input still fits. */
    keepRef: (key: string) => (node: ComponentRef<typeof View> | null) => { keeps.current[key] = node; },
    onScrollLayout: (e: { nativeEvent: { layout: { height: number } } }) => {
      viewport.current = e.nativeEvent.layout.height;
      // R85: the window grows back in steps after the keyboard goes (the root's keyboard pad, then the screen's bottom inset): the
      // timers above ran on a height between the two, and the delivery sign-in at text 2.0 stayed scrolled with its country code under
      // the header and the field cut in half (the sweep read it as the wrong market). Each growth runs the closed rule again.
      if (!Keyboard.isVisible() && Date.now() - closedAt.current < 3000) void toAnchor(true);
      else relayout();
    },
  };
}
