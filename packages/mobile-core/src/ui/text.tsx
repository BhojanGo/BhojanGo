// The Text every screen uses (never react-native's: the bhojango-native/no-native-text lint rule fails the import).
// It is RN's Text plus the type scale's cap on the Android text-size setting: the role is found from the size in
// `style` (type.h2, textStyles(...)), and the cap is that role's (headings and titles 1.3, body and secondary 2.0,
// buttons, chips, tab bar, search hint and captions 1.5). An explicit maxFontSizeMultiplier wins (chips, the tab bar and
// the search hint pass CONTROL_FONT_SCALE). A Text with no size of its own (emphasis nested inside a sized Text) inherits.
// R61: a sized Text does its own scaling (type.ts, scaledText): RN's font scaling is off, the glyphs are size x the phone's
// setting (capped), and the line box is always ratio x that size, so no setting leaves a line shorter than its glyphs.
// R63: a label, button, tab or nav item is never cut to "ORDE…". The UI tree a screen check reads holds the whole string, so
// outside production a Text with numberOfLines says when it was cut ("[truncated] <testID> | <text>" in the app's log, which
// the screen walk reads). Only long free text (a dish description, a kitchen's or a place's name) may end in an ellipsis:
// it passes longText.
import React, { useRef } from "react";
import { PixelRatio, StyleSheet, Text as RNText, type TextProps } from "react-native";

import { appEnv } from "../env";
import { wasTruncated } from "./truncated";
import { capForSize, scaledText, typeScript } from "./type";
import { walkLog } from "../walk-log";

type Props = TextProps & { /** long free text: an ellipsis is the design (never a label, button, tab or nav item) */ longText?: boolean };

const REPORT = appEnv() !== "production";
type TextLayout = Parameters<NonNullable<TextProps["onTextLayout"]>>[0];

function plain(children: React.ReactNode): string | null {
  if (typeof children === "string" || typeof children === "number") return String(children);
  if (Array.isArray(children) && children.every((c) => typeof c === "string" || typeof c === "number")) return children.join("");
  return null;
}

function useTruncationReport(props: Props) {
  const told = useRef<string | null>(null);
  if (!REPORT || !props.numberOfLines || props.longText) return {};
  const full = plain(props.children);
  return {
    onTextLayout: (e: TextLayout) => {
      props.onTextLayout?.(e);
      const cut = wasTruncated(e.nativeEvent.lines, props.numberOfLines!, full);
      const key = cut ? `${props.testID ?? ""}|${full ?? e.nativeEvent.lines.map((l: { text: string }) => l.text).join("")}` : null;
      if (cut && key !== told.current) walkLog(`[truncated] ${props.testID ?? ""} | ${(full ?? "").slice(0, 80)}`);
      told.current = key;
    },
  };
}

export function Text({ style, maxFontSizeMultiplier, longText, ...rest }: Props) {
  const report = useTruncationReport({ ...rest, longText });
  const flat = StyleSheet.flatten(style);
  const size = flat?.fontSize;
  if (size == null) return <RNText style={style} maxFontSizeMultiplier={maxFontSizeMultiplier} {...rest} {...report} />;
  const cap = maxFontSizeMultiplier ?? capForSize(size);
  const ratio = flat?.lineHeight != null ? flat.lineHeight / size : undefined;
  const { fontSize, lineHeight } = scaledText(size, ratio, rest.allowFontScaling === false ? 1 : PixelRatio.getFontScale(), cap, typeScript());
  return <RNText {...rest} {...report} allowFontScaling={false} style={[style, { fontSize, lineHeight }]} />;
}
