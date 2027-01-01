// A bar pinned to the bottom of a screen (a Save or Add button): it clears the system navigation, and the content above
// it ends with the bar's own height + 16 dp, so the last row is never under it. Measure the bar, pad the scroller:
//   const bar = useStickyBar();
//   <ScrollView contentContainerStyle={{ paddingBottom: bar.clearance }} /> <View onLayout={bar.onLayout} style={{ paddingBottom: bar.padBottom(space[5]) }} />
import { useState } from "react";
import type { LayoutChangeEvent } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useKeyboardOpen } from "./keyboard-inset";

import { space } from "./theme";

export function useStickyBar() {
  const [height, setHeight] = useState(0);
  // R84: no navigation inset while the keyboard is up (the app root is padded by all the keyboard covers, see Screen)
  const nav = useSafeAreaInsets().bottom;
  const inset = useKeyboardOpen() ? 0 : nav;
  return {
    /** Hand to the bar's onLayout. */
    onLayout: (e: LayoutChangeEvent) => setHeight(Math.round(e.nativeEvent.layout.height)),
    /** The bar's own bottom padding: its design padding, or the navigation inset + 12 where that is more. */
    padBottom: (design: number) => Math.max(design, inset + space[3]),
    /** The scroller's paddingBottom: the bar's height + 16 dp. */
    clearance: height + space[4],
    height,
  };
}
