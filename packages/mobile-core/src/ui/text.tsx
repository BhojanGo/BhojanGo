// The Text every screen uses (never react-native's: the bhojango-native/no-native-text lint rule fails the import).
// It is RN's Text plus the type scale's cap on the Android text-size setting: the role is found from the size in
// `style` (type.h2, textStyles(...)), and maxFontSizeMultiplier is that role's cap (headings and titles 1.3,
// body and secondary 2.0, buttons, chips, tab bar, search hint and captions 1.5). An explicit
// maxFontSizeMultiplier wins (chips, the tab bar and the search hint pass CONTROL_FONT_SCALE). A Text with no
// size of its own (emphasis nested inside a sized Text) inherits its parent's cap.
import React from "react";
import { PixelRatio, Platform, StyleSheet, Text as RNText, type TextProps } from "react-native";

import { capForSize, dropsLineHeight } from "./type";

export function Text({ style, maxFontSizeMultiplier, ...rest }: TextProps) {
  const size = StyleSheet.flatten(style)?.fontSize;
  const cap = maxFontSizeMultiplier ?? (size == null ? undefined : capForSize(size));
  const flat = StyleSheet.flatten(style);
  // Android: above the role's cap the fixed line box outgrows the capped glyphs unevenly (type.ts, dropsLineHeight): use the font's own.
  const drop = Platform.OS === "android" && flat?.lineHeight != null && size != null && dropsLineHeight(PixelRatio.getFontScale(), cap, flat.lineHeight / size);
  return <RNText style={drop ? [style, { lineHeight: undefined }] : style} maxFontSizeMultiplier={cap} {...rest} />;
}
