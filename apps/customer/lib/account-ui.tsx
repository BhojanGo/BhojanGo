// Building blocks the account screens share: the top bar with a back button,
// section cards, labelled rows, menu rows, stars and a status line.
import { Text, color, radius, space, textStyles, type, useI18n, touch, size, measure } from "@bhojango/mobile-core";
import { router, type Href } from "expo-router";
import type { ReactNode } from "react";
import { Pressable, StyleSheet, View, type StyleProp, type TextStyle, type ViewStyle } from "react-native";

import { Icon, type IconName } from "./icons";

/** Back (to `fallback` when the screen was opened by a link) and the screen's title. */
export function ScreenBar({ title, fallback = "/account", testID }: { title: string; fallback?: Href; testID?: string }) {
  const { t } = useI18n();
  return (
    <View style={ui.bar}>
      <Pressable testID="back" accessibilityRole="button" accessibilityLabel={t("common.back")} hitSlop={6}
        onPress={() => (router.canGoBack() ? router.back() : router.replace(fallback))} style={ui.back}>
        <Icon name="back" />
      </Pressable>
      <Text testID={testID} accessibilityRole="header" style={[type.h3, { flex: 1, color: color.kohl }]}>{title}</Text>
    </View>
  );
}

export function Section({ title, note, children, style, testID }: {
  title?: string; note?: string; children: ReactNode; style?: StyleProp<ViewStyle>; testID?: string;
}) {
  return (
    <View testID={testID} style={[ui.card, style]}>
      {title ? <Text accessibilityRole="header" style={ui.h2}>{title}</Text> : null}
      {note ? <Text style={ui.muted}>{note}</Text> : null}
      {children}
    </View>
  );
}

/** label | value (+ note) | action. */
export function Row({ label, value, note, action, last }: { label: string; value: ReactNode; note?: ReactNode; action?: ReactNode; last?: boolean }) {
  return (
    <View style={[ui.row, last && { borderBottomWidth: 0 }]}>
      <View style={{ flex: 1, gap: space[1] }}>
        <Text style={[type.label, { color: color.muted }]}>{label}</Text>
        <Text style={[type.label, { color: color.kohl }]}>{value}</Text>
        {note ? <Text style={ui.small}>{note}</Text> : null}
      </View>
      {action}
    </View>
  );
}

/** A row in the account menu: icon, label, a short value, then a chevron. */
export function MenuRow({ label, value, icon, href, testID, last }: {
  label: string; value?: string; icon: IconName; href: Href; testID: string; last?: boolean;
}) {
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityLabel={value ? `${label}, ${value}` : label} onPress={() => router.push(href)}
      style={({ pressed }) => [ui.menu, last && { borderBottomWidth: 0 }, pressed && { opacity: 0.7 }]}>
      <View style={ui.menuIcon}><Icon name={icon} size={size.icon} stroke={color.peacockDeep} /></View>
      <View style={{ flex: 1 }}>
        <Text style={[type.label, { color: color.kohl }]}>{label}</Text>
        {value ? <Text style={ui.small}>{value}</Text> : null}
      </View>
      <Icon name="arrow" size={size.iconSm} stroke={color.muted} />
    </Pressable>
  );
}

/** A text button in Peacock (edit, remove, make default). */
export function LinkButton({ title, onPress, danger, testID, disabled }: { title: string; onPress: () => void; danger?: boolean; testID?: string; disabled?: boolean }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" hitSlop={8} onPress={onPress} disabled={disabled} style={{ opacity: disabled ? 0.5 : 1, minHeight: touch.min, minWidth: touch.min, justifyContent: "center", alignItems: "center" }}>
      <Text style={[type.label, { color: danger ? color.chili : color.peacock }]}>{title}</Text>
    </Pressable>
  );
}

/** Five stars, `value` of them filled. */
export function Stars({ value, size = 22 }: { value: number; size?: number }) {
  return (
    <View style={{ flexDirection: "row", gap: space[1] }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {[1, 2, 3, 4, 5].map((n) => (
        <Icon key={n} name="star" size={size} stroke={n <= value ? color.kesar : color.lineStrong} fill={n <= value ? color.kesar : "none"} />
      ))}
    </View>
  );
}

/** Loading, an error with a retry, or nothing. */
export function Status({ loading, error, onRetry }: { loading?: boolean; error?: string | null; onRetry?: () => void }) {
  const { t } = useI18n();
  if (loading) return <Text accessibilityRole="progressbar" style={ui.muted}>{t("account.loading")}</Text>;
  if (!error) return null;
  return (
    <View style={{ gap: space[2] }}>
      <Text accessibilityRole="alert" style={ui.muted}>{error}</Text>
      {onRetry ? <LinkButton title={t("common.retry")} onPress={onRetry} /> : null}
    </View>
  );
}

type ViewKey = "screen" | "scroll" | "bar" | "back" | "card" | "row" | "menu" | "menuIcon";
type TextKey = "h2" | "muted" | "small" | "error" | "ok" | "eyebrow";

/** The account screens' shared styles (text in the type scale, in the language's face). */
export const ui: Readonly<Record<ViewKey, ViewStyle> & Record<TextKey, TextStyle>> = textStyles(StyleSheet.create({
  screen: { flex: 1, backgroundColor: color.porcelain },
  // R66: a form page keeps its measure and sits in the middle of a wide screen
  scroll: { padding: space[5], gap: space[4], paddingBottom: space[8] * 2, ...measure(size.form) },
  bar: { flexDirection: "row", alignItems: "center", gap: space[3], paddingHorizontal: space[5], paddingVertical: space[3] },
  back: { width: touch.min, height: touch.min, borderRadius: radius.pill, backgroundColor: color.white, alignItems: "center", justifyContent: "center" },
  card: { backgroundColor: color.white, borderRadius: radius.card, padding: space[4], gap: space[3] },
  row: { flexDirection: "row", alignItems: "center", gap: space[3], paddingVertical: space[3], borderBottomWidth: 1, borderBottomColor: color.line },
  menu: { flexDirection: "row", alignItems: "center", gap: space[3], minHeight: touch.primary, paddingVertical: space[2], borderBottomWidth: 1, borderBottomColor: color.line },
  menuIcon: { width: size.avatar, height: size.avatar, borderRadius: radius.pill, backgroundColor: color.peacockTint, alignItems: "center", justifyContent: "center" },
}), {
  h2: ["h3", { color: color.kohl }],
  muted: ["small", { color: color.muted }],
  small: ["small", { color: color.muted }],
  error: ["small", { color: color.chili }],
  ok: ["label", { color: color.peacockDeep }],
  eyebrow: ["caption", { color: color.muted }],
});
