// The Text every screen uses (never react-native's: the bhojango-native/no-native-text lint rule fails the import).
// It is RN's Text plus the type scale's cap on the Android text-size setting: the role is found from the size in
// `style` (type.h2, textStyles(...)), and maxFontSizeMultiplier is that role's cap (headings and titles 1.3,
// body and secondary 2.0, buttons, chips, tab bar, search hint and captions 1.5). An explicit
// maxFontSizeMultiplier wins (chips, the tab bar and the search hint pass CONTROL_FONT_SCALE). A Text with no
// size of its own (emphasis nested inside a sized Text) inherits its parent's cap.
import React from "react";
import { StyleSheet, Text as RNText, type TextProps } from "react-native";

import { capForSize } from "./type";

export function Text({ style, maxFontSizeMultiplier, ...rest }: TextProps) {
  const size = StyleSheet.flatten(style)?.fontSize;
  const cap = maxFontSizeMultiplier ?? (size == null ? undefined : capForSize(size));
  return <RNText style={style} maxFontSizeMultiplier={cap} {...rest} />;
}
