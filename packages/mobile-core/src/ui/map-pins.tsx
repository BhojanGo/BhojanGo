// R68: each map pin's spot on screen, for the screen pipeline. The pins themselves (MapLibre markers) never show in the
// accessibility tree the pipeline reads, so a hairline mark stands at each pin's spot (pinPoint, from the bounds the map reports) with
// the test id map-pin-<name>, or map-pin-<name>-out when the spot is outside the map. tools/mobile/r67_sense.py checks the
// spots against the cards' real bounds: on a phone every pin must be in the open map, not under the sheet or the pills.
import { View } from "react-native";

import { pinPoint, type LatLng, type LngLatBounds } from "../mapfit";
import { size } from "./theme";

export function MapPins({ bounds, width, height, pins }: {
  bounds: LngLatBounds | null; width: number; height: number; pins: Record<string, LatLng | null | undefined>;
}) {
  const marks = Object.entries(pins).flatMap(([name, p]) => {
    const at = p ? pinPoint(bounds, width, height, p) : null;
    if (!at) return [];
    const out = at.x < 0 || at.y < 0 || at.x > width || at.y > height;
    const half = size.hair / 2;
    const left = Math.min(Math.max(at.x, 0), width - size.hair) - half, top = Math.min(Math.max(at.y, 0), height - size.hair) - half;
    return [<View key={name} testID={`map-pin-${name}${out ? "-out" : ""}`} collapsable={false} pointerEvents="none"
      style={{ position: "absolute", left: Math.max(0, left), top: Math.max(0, top), width: size.hair, height: size.hair }} />];
  });
  return <>{marks}</>;
}
