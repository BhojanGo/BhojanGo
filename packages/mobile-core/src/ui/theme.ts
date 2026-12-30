// Design tokens for the Expo apps (P16), from the one source in @bhojango/ui/tokens.
import { color, dark, radius } from "@bhojango/ui/tokens";
import { Dimensions, type TextStyle } from "react-native";

import { size, space, touch } from "./responsive";
import { face, setTypeHeight, setTypeWidth } from "./type";

// R66: spacing, sizes and tap targets grow with the screen (./responsive). Styles made at import (StyleSheet.create) read
// them then, so the screen's size is known before any screen module runs: the window's shorter side, now.
{
  const w = Dimensions.get("window");
  setTypeWidth(Math.min(w.width, w.height));
  setTypeHeight(w.height);
}

export { color, dark, radius, size, space, touch };

/**
 * The face for a weight, in the language's script, with no size: for nested
 * emphasis inside a Text that already has a size from a `type` token.
 * Sizes come only from the type scale (./type.ts): style={[type.label, ...]}.
 */
export function textFont(weight: "400" | "600" | "700" = "400"): TextStyle {
  return face(weight);
}

/** The heading face (Inter 700), no size. Prefer type.display / type.h1 / type.h2. */
export function displayFont(): TextStyle {
  return face("700");
}

/** Shadows (RN has no box-shadow strings): floating cards, the tab bar, sheets. */
export const elevation = {
  float: { shadowColor: color.kohl, shadowOpacity: 0.08, shadowRadius: 24, shadowOffset: { width: 0, height: space[2] }, elevation: 4 },
  bar: { shadowColor: color.kohl, shadowOpacity: 0.28, shadowRadius: 32, shadowOffset: { width: 0, height: space[3] }, elevation: 12 },
  sheet: { shadowColor: color.kohl, shadowOpacity: 0.12, shadowRadius: 40, shadowOffset: { width: 0, height: -space[2] }, elevation: 16 },
} as const;
