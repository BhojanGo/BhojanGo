// The Text every screen uses (never react-native's: the bhojango-native/no-native-text lint rule fails the import).
// It is RN's Text plus the type scale's cap on the Android text-size setting: the role is found from the size in
// `style` (type.h2, textStyles(...)), and the cap is that role's (headings and titles 1.3, body and secondary 2.0,
// buttons, chips, tab bar, search hint and captions 1.5). An explicit maxFontSizeMultiplier wins (chips, the tab bar and
// the search hint pass CONTROL_FONT_SCALE). A Text with no size of its own (emphasis nested inside a sized Text) inherits.
// R61: a sized Text does its own scaling (type.ts, scaledText): RN's font scaling is off, the glyphs are size x the phone's
// setting (capped), and the line box is always ratio x that size, so no setting leaves a line shorter than its glyphs.
import React from "react";
import { PixelRatio, StyleSheet, Text as RNText, type TextProps } from "react-native";

import { capForSize, scaledText, typeScript } from "./type";

export function Text({ style, maxFontSizeMultiplier, ...rest }: TextProps) {
  const flat = StyleSheet.flatten(style);
  const size = flat?.fontSize;
  if (size == null) return <RNText style={style} maxFontSizeMultiplier={maxFontSizeMultiplier} {...rest} />;
  const cap = maxFontSizeMultiplier ?? capForSize(size);
  const ratio = flat?.lineHeight != null ? flat.lineHeight / size : undefined;
  const { fontSize, lineHeight } = scaledText(size, ratio, rest.allowFontScaling === false ? 1 : PixelRatio.getFontScale(), cap, typeScript());
  return <RNText {...rest} allowFontScaling={false} style={[style, { fontSize, lineHeight }]} />;
}
