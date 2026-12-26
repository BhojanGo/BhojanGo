// The partner tablet's pieces, as drawn on PartnerOrders.html / PartnerMenu.html
// (1194 × 834 landscape): the dark side rail, pills, cards, segmented choices.
import { Text, color, dark, displayFont, radius, space, textFont, textStyles, touch, type, size } from "@bhojango/mobile-core";
import type { ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, View, type StyleProp, type TextStyle, type ViewStyle } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";

export const tone = {
  ...color,
  rail: color.kohl,
  railOn: dark.raised,
  railText: dark.muted,
  kesarSoft: color.kesarTint, // preparing badge, notes
  kesarInk: color.kesarInk,
  reject: color.chiliDeep,
};

export { color, displayFont, radius, textFont };

const PATHS = {
  orders: "M6 3h12l1 18H5zM9 7a3 3 0 0 0 6 0",
  menu: "M4 6h16M4 12h16M4 18h10",
  payouts: "M3 10h18L12 4zM5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18",
  help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17h.01",
  back: "M15 5l-7 7 7 7",
  chevron: "m9 6 6 6-6 6",
  check: "m5 12 5 5 9-10",
  search: "M11 4a7 7 0 1 1 0 14 7 7 0 0 1 0-14zM20 20l-4.3-4.3",
  close: "M6 6l12 12M18 6 6 18",
  doc: "M7 3h7l5 5v13H7zM14 3v5h5",
  bell: "M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 21h4",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5h.01",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 22, stroke = color.kohl, weight = 2 }: { name: IconName; size?: number; stroke?: string; weight?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth={weight} strokeLinecap="round" strokeLinejoin="round">
      <Path d={PATHS[name]} />
    </Svg>
  );
}

export function Mark({ size = 40 }: { size?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 40 40" accessibilityLabel="BhojanGo">
      <Circle cx={20} cy={20} r={20} fill={color.peacock} />
      <Path d="M14 9.5v17" stroke={color.white} strokeWidth={3.6} strokeLinecap="round" fill="none" />
      <Circle cx={20.5} cy={23} r={6} fill="none" stroke={color.white} strokeWidth={3.6} />
      <Path d="M19 14c-1.1-1.3 1.1-2.4 0-4M23.5 14c-1.1-1.3 1.1-2.4 0-4" stroke={color.kesarBright} strokeWidth={1.8} strokeLinecap="round" fill="none" />
    </Svg>
  );
}

type Kind = "primary" | "dark" | "outline" | "danger";

export function Btn({ title, onPress, kind = "outline", height = 48, disabled, busy, style, grow, testID, label, textStyle }: {
  title: string; onPress?: () => void; kind?: Kind; height?: number; disabled?: boolean; busy?: boolean;
  style?: StyleProp<ViewStyle>; grow?: boolean; testID?: string; label?: string;
  /** R54: the kitchen board's buttons pass its larger label (lib/orderCards.tsx k.label) */
  textStyle?: TextStyle;
}) {
  const k = BTN[kind];
  return (
    <Pressable testID={testID} accessibilityRole="button"
      // Always a label: without one Android left a stale "busy" description after a busy press (R11).
      accessibilityLabel={label ?? title} accessibilityState={{ disabled: disabled || busy, busy }}
      disabled={disabled || busy} onPress={onPress}
      // R27: a minimum height, and the title wraps to a second line rather than being cut
      // ("Set up payouts with …" on a narrow panel).
      style={({ pressed }) => [s.btn, { minHeight: height, backgroundColor: k.bg, borderColor: k.border ?? k.bg, borderWidth: k.border ? 1.5 : 0,
        opacity: disabled ? 0.45 : pressed ? 0.85 : 1 }, grow && { flexGrow: 1 }, style]}>
      {busy ? <ActivityIndicator color={k.fg} /> : null}
      <Text style={[textStyle ?? type.label, { color: k.fg, flexShrink: 1, textAlign: "center" }]}>{title}</Text>
    </Pressable>
  );
}

const BTN: Record<Kind, { bg: string; fg: string; border?: string }> = {
  primary: { bg: color.peacock, fg: color.white },
  dark: { bg: color.kohl, fg: color.white },
  outline: { bg: color.white, fg: color.kohl, border: color.lineStrong },
  danger: { bg: color.white, fg: tone.reject, border: color.lineStrong },
};

export function Segmented<T extends string | number>({ options, value, onChange, label, height = touch.min, textStyle }: {
  options: { value: T; label: string }[]; value: T; onChange: (v: T) => void; label: string; height?: number; textStyle?: TextStyle;
}) {
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={s.seg}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <Pressable key={String(o.value)} accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={`${label} ${o.label}`}
            onPress={() => onChange(o.value)} style={[s.segBtn, { minHeight: height }, on && s.segOn]}>
            <Text style={[textStyle ?? type.label, { color: on ? color.kohl : color.muted }]}>{o.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Count({ n, bg, fg }: { n: number; bg: string; fg: string }) {
  return (
    <View style={[s.count, { backgroundColor: bg }]}><Text style={[type.caption, { color: fg }]}>{n}</Text></View>
  );
}

export function Card({ children, style, highlight }: { children: ReactNode; style?: StyleProp<ViewStyle>; highlight?: boolean }) {
  return <View style={[s.card, highlight && s.cardHi, style]}>{children}</View>;
}

/** The partner screens' text styles: the type scale (phone sizes, tablet too), in the language's face. */
export const t: Readonly<Record<"h1" | "big" | "title" | "body" | "muted" | "label", TextStyle>> = textStyles({
  h1: ["h2", { color: color.kohl }],
  big: ["h1", { color: color.kohl }],
  title: ["h3", { color: color.kohl }],
  body: ["body", { color: color.kohl }],
  muted: ["small", { color: color.muted }],
  label: ["label", { color: color.kohl }],
});

const s = StyleSheet.create({
  btn: { borderRadius: radius.pill, paddingHorizontal: space[5], paddingVertical: space[2], alignItems: "center", justifyContent: "center", flexDirection: "row", gap: space[2] },
  seg: { flexDirection: "row", padding: space[1], borderRadius: radius.pill, backgroundColor: color.porcelain },
  segBtn: { flex: 1, borderRadius: radius.pill, alignItems: "center", justifyContent: "center" },
  segOn: { backgroundColor: color.white, shadowColor: color.kohl, shadowOpacity: 0.12, shadowRadius: 3, shadowOffset: { width: 0, height: space[2] }, elevation: 2 },
  count: { minWidth: size.iconMd, minHeight: size.iconMd, paddingHorizontal: space[2], borderRadius: radius.pill, alignItems: "center", justifyContent: "center" },
  card: { backgroundColor: color.white, borderRadius: radius.card, borderWidth: 1, borderColor: color.line, padding: space[5], gap: space[3] },
  cardHi: {
    borderWidth: 2, borderColor: color.peacock, gap: space[4],
    shadowColor: color.peacock, shadowOpacity: 0.14, shadowRadius: 24, shadowOffset: { width: 0, height: space[2] }, elevation: 6,
  },
}) as Record<string, ViewStyle>;
