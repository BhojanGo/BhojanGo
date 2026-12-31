// R66: the layout by screen class (./responsive): the hook every screen reads, and the three containers that make a
// screen adapt instead of stretching a phone layout across a tablet.
//   const cls = useWindowClass();                      "compact" | "medium" | "expanded"
//   <Content>…</Content>                               a form or a text page: never wider than its measure, centred
//   <Grid min={size.card}>{cards}</Grid>               as many columns as fit (one on a phone, two on medium, more wider)
//   <Panes list={<Orders/>} detail={<Order/>} />       expanded: list beside detail; narrower: the list, or the detail when chosen
import React, { Children, type ReactNode } from "react";
import { useWindowDimensions, View, type StyleProp, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { measure, size, space, windowClassFor, type WindowClass } from "./responsive";

export { measure };

/** The screen's class from the window's width, live (a tablet turned, a foldable opened, split screen). */
export function useWindowClass(): WindowClass {
  return windowClassFor(useWindowDimensions().width);
}

/** The window, its class and whether it is upright: the one breakpoint read every screen shares. */
export function useScreenLayout(): { width: number; height: number; cls: WindowClass; compact: boolean; expanded: boolean; portrait: boolean } {
  const { width, height } = useWindowDimensions();
  const cls = windowClassFor(width);
  return { width, height, cls, compact: cls === "compact", expanded: cls === "expanded", portrait: height > width };
}

/** R81: the height a screen can draw in, without the status and navigation bars. Android 15 draws edge to edge, so its
 * window height counts both bars (a Galaxy S21 with 3-button navigation reports 800 dp and has 728); older Android leaves
 * the navigation bar out. A "short window" rule must use this, not the window height. */
export function useUsableHeight(): number {
  const { height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  return Math.round(height - insets.top - insets.bottom);
}

/** Content kept to a readable measure and centred: a form (size.form) or a text page (size.content, the default). */
export function Content({ measure: width, style, children }: { measure?: number; style?: StyleProp<ViewStyle>; children?: ReactNode }) {
  return <View style={[measure(width), style]}>{children}</View>;
}

/**
 * Cards in columns: as many as fit at `min` wide each (default size.card), at most `max`; one column on a phone.
 * Each child gets an equal share of the row; a short last row keeps the same card width.
 */
/** A grid of cards: as many columns as fit cards `min` wide (one on a phone). R67: `width`, the box it fills when that is a pane
 *  narrower than the window (the menu beside a cart): the columns are counted from it. */
export function Grid({ min, max = 4, gap, children, style, width: box }: { min?: number; max?: number; gap?: number; children?: ReactNode; style?: StyleProp<ViewStyle>; width?: number }) {
  const { width: win } = useWindowDimensions();
  const width = box && box > 0 ? box : win;
  const cls = windowClassFor(width);
  const g = gap ?? space[3];
  const items = Children.toArray(children);
  const cols = cls === "compact" ? 1 : Math.max(1, Math.min(max, items.length || 1, Math.floor((width - 2 * space[5] + g) / ((min ?? size.card) + g))));
  if (cols === 1) return <View style={[{ gap: g }, style]}>{items}</View>;
  const rows: ReactNode[][] = [];
  for (let i = 0; i < items.length; i += cols) rows.push(items.slice(i, i + cols));
  return (
    <View style={[{ gap: g }, style]}>
      {rows.map((row, r) => (
        <View key={r} style={{ flexDirection: "row", gap: g, alignItems: "stretch" }}>
          {row.map((c, i) => <View key={i} style={{ flex: 1, minWidth: 0 }}>{c}</View>)}
          {row.length < cols ? Array.from({ length: cols - row.length }, (_, i) => <View key={`pad${i}`} style={{ flex: 1 }} />) : null}
        </View>
      ))}
    </View>
  );
}

/**
 * List + detail. Expanded (≥ 840 dp): the list pane (size.railLg wide, or `listWidth`) beside the detail, a hairline between.
 * Narrower: `showDetail` picks one pane (the phone's list, then the detail it opens).
 * `side="end"` puts the narrow pane after the wide one (a menu with its cart on the right).
 * R67: `from="medium"` shows both panes from 600 dp (the customer's home: the kitchens beside the menu, or an empty state).
 */
export function Panes({ list, detail, showDetail = false, listWidth, side = "start", style, divider, from = "expanded" }: {
  list: ReactNode; detail: ReactNode; showDetail?: boolean; listWidth?: number; side?: "start" | "end"; style?: StyleProp<ViewStyle>; divider?: string;
  from?: "medium" | "expanded";
}) {
  const cls = useWindowClass();
  if (cls === "compact" || (cls === "medium" && from === "expanded")) return <View style={[{ flex: 1 }, style]}>{showDetail ? detail : list}</View>;
  const narrow = <View style={{ width: listWidth ?? size.railLg, minWidth: 0 }}>{side === "start" ? list : detail}</View>;
  const wide = <View style={{ flex: 1, minWidth: 0 }}>{side === "start" ? detail : list}</View>;
  const line = divider ? <View style={{ width: 1, backgroundColor: divider }} /> : null;
  return (
    <View style={[{ flex: 1, flexDirection: "row" }, style]}>
      {side === "start" ? <>{narrow}{line}{wide}</> : <>{wide}{line}{narrow}</>}
    </View>
  );
}
