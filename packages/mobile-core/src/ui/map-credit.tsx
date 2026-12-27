// R69: a map's tile credit as a compact control, the way MapLibre's own compact attribution works: a small "i" in the
// map's bottom-right corner that opens the full credit (a link to its copyright page) and closes again on its own.
//
// Where it sits: the corner square of the map's fit margin (the camera keeps every pin at least `touch.min` dp from the map's
// open edges), so a fitted pin is never under it. It never moves into a sheet or off the screen. Its touch area is the full
// `touch.min` square; the visible mark is a small circle in its corner.
//
// Test ids: map-attribution (the control), map-attribution-text (the open credit).
import { useEffect, useState } from "react";
import { Linking, Pressable, View } from "react-native";
import Svg, { Circle, Rect } from "react-native-svg";

import { Text } from "./text";
import { size, space, touch } from "./theme";
import { type } from "./type";

/** The OpenFreeMap tiles' credit: OSM's own wording first (a legal notice, the same in every language). */
export const MAP_CREDIT = "© OpenStreetMap contributors · OpenMapTiles · OpenFreeMap";
export const MAP_CREDIT_URL = "https://www.openstreetmap.org/copyright";
const OPEN_MS = 8000;

export function MapCredit({ bottom = 0, right = 0, left, ground, ink, label }: {
  /** dp from the map's bottom and right edges to the corner square: what covers the map there (a sheet, a pane). */
  bottom?: number; right?: number;
  /** Instead of the right corner: dp from the map's left edge (a band whose right end holds a control, e.g. Help); the credit then opens to the right. */
  left?: number;
  /** The mark's and the open credit's background and text colours (light maps: white and kohl; the rider's night map). */
  ground: string; ink: string;
  /** The control's spoken name, e.g. "Map credits". */
  label: string;
}) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const id = setTimeout(() => setOpen(false), OPEN_MS);
    return () => clearTimeout(id);
  }, [open]);
  const mark = size.iconMd;
  return (
    <>
      {open ? (
        <Text testID="map-attribution-text" accessibilityRole="link" maxFontSizeMultiplier={1.2}
          onPress={() => void Linking.openURL(MAP_CREDIT_URL).catch(() => undefined)}
          style={[type.small, {
            position: "absolute", ...(left == null ? { right: right + touch.min, textAlign: "right" as const } : { left: left + touch.min }),
            bottom: bottom + space[2], maxWidth: "75%", color: ink,
            backgroundColor: ground, paddingHorizontal: space[2], paddingVertical: space[1], borderRadius: space[1], overflow: "hidden",
          }]}>
          {MAP_CREDIT}
        </Text>
      ) : null}
      <Pressable testID="map-attribution" accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ expanded: open }}
        onPress={() => setOpen((o) => !o)}
        style={{ position: "absolute", ...(left == null ? { right } : { left }), bottom, width: touch.min, height: touch.min, alignItems: left == null ? "flex-end" : "flex-start", justifyContent: "flex-end", padding: space[2] }}>
        <View pointerEvents="none">
          <Svg width={mark} height={mark} viewBox="0 0 24 24">
            <Circle cx={12} cy={12} r={11} fill={ground} />
            <Circle cx={12} cy={7.2} r={1.6} fill={ink} />
            <Rect x={10.6} y={10} width={2.8} height={8} rx={1.2} fill={ink} />
          </Svg>
        </View>
      </Pressable>
    </>
  );
}
