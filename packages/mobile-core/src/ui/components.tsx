// The design system for the Expo apps (P16): the same components as
// @bhojango/ui on the web, in React Native, from the same tokens.
import { billTotal, payeeOf, shownLines, type BillLine } from "@bhojango/ui/bill";
import { useEffect, useRef, useState, type ComponentRef, type ReactNode } from "react";
import {
  ActivityIndicator, Animated, Image, Keyboard, Modal, Platform, Pressable, ScrollView, StyleSheet, TextInput, useWindowDimensions, View,
  type LayoutChangeEvent, type PressableProps, type StyleProp, type TextInputProps, type TextStyle, type ViewStyle,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, Ellipse, Path, Rect } from "react-native-svg";

import { billLineLabel } from "@bhojango/i18n";

import { useI18n, useLocaleStore } from "../i18n";
import { TAB_BAR_HEIGHT } from "../tabbar";
import { color, dark, elevation, radius, space, textFont, touch, size } from "./theme";
import { fontScale } from "./fonts";
import { keyboardOverlap } from "./keyboard-overlap";
import { Text } from "./text";
import { CONTROL_FONT_SCALE, DENSE_FONT_SCALE, field, num, textStyles, type, type TypeRole } from "./type";

// ── text ──────────────────────────────────────────────────────────────────────

/**
 * Text in a role of the type scale (./type.ts), in Kohl unless `style` says otherwise.
 *   <T variant="h2" accessibilityRole="header">…</T>   <T variant="label" style={num}>{money(x)}</T>
 * Never give it a fontSize: pick the role.
 */
export function T({ variant = "body", style, children, ...rest }: {
  variant?: TypeRole;
  style?: StyleProp<TextStyle>;
  children: ReactNode;
  numberOfLines?: number;
  accessibilityRole?: "header" | "text" | "link";
  testID?: string;
  maxFontSizeMultiplier?: number;
  onLayout?: (e: LayoutChangeEvent) => void;
}) {
  useLocaleStore((s) => s.script); // re-render when the language's faces arrive
  return (
    <Text style={[{ color: color.kohl }, type[variant], style]} {...rest}>
      {children}
    </Text>
  );
}

/** The same as T (its older name). */
export const Txt = T;

// ── buttons ──────────────────────────────────────────────────────────────────

type ButtonVariant = "primary" | "secondary" | "ghost" | "rider" | "danger";

export function Button({ title, variant = "primary", size = "md", loading, disabled, block, style, ...rest }: PressableProps & {
  title: string;
  variant?: ButtonVariant;
  /** md 48, lg 56 (main action), rider 64 */
  size?: "md" | "lg";
  loading?: boolean;
  block?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  const v = BUTTON[variant];
  const height = variant === "rider" ? touch.rider : size === "lg" ? touch.primary : touch.min;
  return (
    <Pressable
      accessibilityRole="button"
      // The title is the label unless the caller gives one: without a label Android kept a
      // stale "busy" description after a loading press (R11). {...rest} below can override it.
      accessibilityLabel={title}
      accessibilityState={{ disabled: disabled || loading, busy: loading }}
      disabled={disabled || loading}
      style={({ pressed }) => [
        styles.button,
        { minHeight: height, paddingVertical: space[2], backgroundColor: v.bg, borderColor: v.border ?? v.bg, opacity: disabled ? 0.5 : pressed ? 0.85 : 1 },
        block ? { alignSelf: "stretch" } : { alignSelf: "flex-start" },
        style,
      ]}
      {...rest}
    >
      {loading ? <ActivityIndicator color={v.fg} /> : null}
      <Text maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[variant === "rider" ? type.h3 : type.label, { color: v.fg, flexShrink: 1, textAlign: "center" }]}>{title}</Text>
    </Pressable>
  );
}

const BUTTON: Record<ButtonVariant, { bg: string; fg: string; border?: string }> = {
  primary: { bg: color.peacock, fg: color.white },
  secondary: { bg: color.white, fg: color.kohl, border: color.lineStrong },
  ghost: { bg: "transparent", fg: color.peacock },
  rider: { bg: color.kesarBright, fg: color.kohl },
  danger: { bg: color.chili, fg: color.white },
};

/** A tappable word that sits next to text ("Edit", "Send it again"): a 48 dp target, not a bare inline Text. */
export function TextLink({ title, onPress, tone, testID }: { title: string; onPress: () => void; tone: string; testID?: string }) {
  return (
    <Pressable testID={testID} accessibilityRole="link" onPress={onPress} hitSlop={8} style={{ minHeight: touch.min, minWidth: touch.min, justifyContent: "center", alignSelf: "flex-start" }}>
      <Text maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[type.label, { color: tone }]}>{title}</Text>
    </Pressable>
  );
}

export function Chip({ label, selected, count, onPress }: { label: string; selected?: boolean; count?: number; onPress?: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      onPress={onPress}
      hitSlop={4}
      style={[styles.chip, selected ? { backgroundColor: color.peacockTint, borderColor: color.peacock } : null]}
    >
      <Text maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[type.label, { color: selected ? color.peacockDeep : color.kohl }]}>{label}</Text>
      {count != null ? (
        <View style={styles.count}>
          <Text style={[type.caption, num, { color: color.kohl }]}>{count}</Text>
        </View>
      ) : null}
    </Pressable>
  );
}

export function Segmented<T extends string>({ options, value, onChange, label, disabled = [] }: {
  options: { value: T; label: string; testID?: string }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  /** R36: options that can't be chosen right now (e.g. Delivery when the address is too far) */
  disabled?: T[];
}) {
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={styles.segmented}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <Pressable
            key={o.value}
            accessibilityRole="radio"
            accessibilityState={{ checked: on, disabled: disabled.includes(o.value) }}
            disabled={disabled.includes(o.value)}
            testID={o.testID}
            onPress={() => onChange(o.value)}
            style={[styles.segment, on && { backgroundColor: color.white, ...elevation.float }, disabled.includes(o.value) && { opacity: 0.45 }]}
          >
            <Text maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[type.label, { color: on ? color.kohl : color.muted }]}>{o.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

// ── surfaces ─────────────────────────────────────────────────────────────────

export function Card({ tone = "flat", padded = true, style, children }: {
  tone?: "flat" | "outline" | "floating" | "dark";
  padded?: boolean;
  style?: StyleProp<ViewStyle>;
  children: ReactNode;
}) {
  return (
    <View
      style={[
        styles.card,
        padded && { padding: space[4] },
        tone === "outline" && { borderWidth: 1, borderColor: color.line },
        tone === "floating" && elevation.float,
        tone === "dark" && { backgroundColor: dark.surface },
        style,
      ]}
    >
      {children}
    </View>
  );
}

// Who gets it, in the website's words (bill.*): the kitchen, BhojanGo, tax, the delivery partner.
// R38: who gets a line, said under its label: "Restaurant", "BhojanGo", "Government", "100% to your delivery partner".
const PAYEE_KEY: Record<string, string> = { KITCHEN: "bill.kitchen", BHOJANGO: "bill.bhojango", TAX: "bill.government", "DELIVERY PARTNER": "bill.to_rider_full" };

interface FairRow { code: string; label: string; payee: string; amount: string; accent?: boolean; struck?: string }

/**
 * The fair bill: every line with who gets the money, then the total. Amounts are
 * formatted by the country (useI18n().money), payees and headings translated.
 * - discounts show who funded them (BHOJANGO or KITCHEN) in Peacock
 * - free delivery (a delivery fee plus an offer of minus that fee) is one row:
 *   the usual fee struck through, then 0, paid by the kitchen or by us
 */
export function FairBill({ lines, currency, totalLabel }: { lines: BillLine[]; currency: string; totalLabel?: string }) {
  const { t, bill: money } = useI18n();  // R37: the bill to the cent: its lines add up to the total
  const payee = (code: string) => t(PAYEE_KEY[code] ?? code);
  const delivery = lines.find((ln) => ln.code === "delivery_fee");
  const free = delivery && lines.find((ln) => ln.code === "promotion" && Number(delivery.amount) > 0 &&
    Math.abs(Number(ln.amount) + Number(delivery.amount)) < 0.005);
  const rows: FairRow[] = [];
  for (const raw of shownLines(lines)) { // a line of 0 (a tax of 0.00) is not shown (R12)
    if (raw === free) continue;
    // R27: every line named in the person's language (Telugu showed "Food", "GST on food").
    const ln = { ...raw, label: billLineLabel(t, raw) };
    const amount = Number(ln.amount);
    if (raw === delivery && free) {
      rows.push({ code: raw.code, label: ln.label, payee: t(free.funded_by === "restaurant" ? "app.bill.kitchens_treat" : "app.bill.on_us"),
                  amount: money(0, currency), struck: money(amount, currency) });
    } else if (ln.code === "promotion") {
      rows.push({ code: raw.code, label: ln.label, payee: t(ln.funded_by === "restaurant" ? "common.kitchen_pays_caps" : "common.bhojango_pays"),
                  amount: money(amount, currency), accent: true });
    } else {
      const to = payeeOf(ln, lines);
      rows.push({ code: raw.code, label: ln.label, payee: payee(to), amount: money(amount, currency) });
    }
  }
  return (
    <View accessibilityLabel={t("checkout.fair_bill")} style={[styles.card, { padding: space[4] }]}>
      <View style={styles.billHead}>
        <T variant="h3">{t("checkout.fair_bill")}</T>
        <Text style={[type.caption, { color: color.peacock }]}>{t("bill.who_gets")}</Text>
      </View>
      {rows.map((r, i) => (
        // R38: two columns: the label (it may wrap) with who gets it under it, then the amount (never wraps)
        <View key={i} style={styles.billRow} testID="bill-line">
          <View style={{ flex: 1 }}>
            <Text style={[text.billLabel, r.accent && { color: color.peacock }]} testID={`bill-label-${r.code}`}>{r.label}</Text>
            <Text style={text.payee} testID="bill-payee">{r.payee}</Text>
          </View>
          <Text style={[text.billAmount, { flexShrink: 0 }, r.accent && { color: color.peacock }]} testID="bill-amount">
            {r.struck ? <Text style={{ color: color.faint, textDecorationLine: "line-through" }}>{r.struck} </Text> : null}
            {r.struck ? <Text style={textFont("700")}>{r.amount}</Text> : r.amount}
          </Text>
        </View>
      ))}
      <View style={styles.billTotal}>
        <Text style={[type.h3, { color: color.kohl }]}>{totalLabel ?? t("checkout.you_pay")}</Text>
        <Text style={[type.h3, num, { color: color.kohl }]} testID="bill-total">{money(billTotal(lines), currency)}</Text>
      </View>
    </View>
  );
}

export function PlateArt({ size = 96, label }: { size?: number; label?: string }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 120 120" accessibilityLabel={label} accessible={!!label}>
      {/* eslint-disable bhojango-native/no-raw-color -- the empty-plate illustration is artwork (food colours), not UI theme */}
      <Circle cx="60" cy="60" r="56" fill={color.white} stroke="#D5DEDF" strokeWidth="2" />
      <Circle cx="60" cy="60" r="44" fill="#FBFAF7" />
      <Ellipse cx="64" cy="66" rx="27" ry="21" fill="#E2B866" />
      <Circle cx="56" cy="60" r="3" fill="#8A4B2A" />
      <Circle cx="70" cy="70" r="3" fill="#8A4B2A" />
      <Circle cx="66" cy="58" r="2.5" fill="#4F7F52" />
      <Circle cx="35" cy="38" r="13" fill={color.white} stroke="#D5DEDF" strokeWidth="2" />
      <Circle cx="35" cy="38" r="9" fill="#F1EFE8" />
      {/* eslint-enable bhojango-native/no-raw-color */}
    </Svg>
  );
}

/** The plate frame: a dish on a round plate on a soft tinted ground. */
export function PlateImage({ uri, label, height = 118, ground = color.plate, size = 96 }: {
  uri?: string | null;
  label: string;
  height?: number;
  ground?: string;
  size?: number;
}) {
  return (
    <View style={{ height, backgroundColor: ground, alignItems: "center", justifyContent: "center" }}>
      {uri ? (
        <Image source={{ uri }} accessibilityLabel={label} style={{ width: size, height: size, borderRadius: size / 2 }} />
      ) : (
        <PlateArt size={size} label={label} />
      )}
    </View>
  );
}

const STATUS: Record<string, { label: string; bg: string; fg: string; border?: string }> = {
  pending_payment: { label: "Waiting for payment", bg: color.porcelain, fg: color.kohl, border: color.line },
  placed: { label: "Placed", bg: color.porcelain, fg: color.kohl, border: color.line },
  accepted: { label: "Accepted", bg: color.peacockTint, fg: color.peacockDeep },
  preparing: { label: "Cooking", bg: color.peacockTint, fg: color.peacockDeep },
  almost_ready: { label: "Almost ready", bg: color.peacockTint, fg: color.peacockDeep },
  ready: { label: "Ready for pickup", bg: color.peacockTint, fg: color.peacockDeep },
  picked_up: { label: "On the way", bg: color.peacockTint, fg: color.peacockDeep },
  delivered: { label: "Delivered", bg: color.kohl, fg: color.white },
  cancelled: { label: "Cancelled", bg: color.white, fg: color.chili, border: color.chili },
};

export function StatusPill({ status, label }: { status: string; label?: string }) {
  const s = STATUS[status] ?? { label: status, bg: color.porcelain, fg: color.kohl };
  return (
    <View style={[styles.pill, { backgroundColor: s.bg, borderColor: s.border ?? s.bg }]}>
      <Text style={[type.caption, { color: s.fg }]}>{label ?? s.label}</Text>
    </View>
  );
}

// ── input ────────────────────────────────────────────────────────────────────

export function Input({ label, hint, error, shape = "field", dark: onDark, trailing, ...rest }: TextInputProps & {
  /** A control inside the field's right end ("Show"), centred on the field whatever the label above it takes. */
  trailing?: ReactNode;
  label?: string;
  hint?: string;
  error?: string;
  shape?: "field" | "pill";
  dark?: boolean;
}) {
  return (
    <View style={{ gap: space[2] }}>
      {label ? <Text style={[type.label, { color: onDark ? dark.text : color.kohl }]}>{label}</Text> : null}
      <View>
      <TextInput disableFullscreenUI
        accessibilityLabel={label ?? rest.placeholder}
        placeholderTextColor={onDark ? dark.muted : color.muted}
        maxFontSizeMultiplier={shape === "pill" ? CONTROL_FONT_SCALE : undefined}
        style={[
          field.body,
          styles.input,
          shape === "pill" ? { borderRadius: radius.pill, minHeight: touch.primary, borderWidth: 0, ...elevation.float } : null,
          error ? { borderColor: color.chili } : null,
          onDark ? { backgroundColor: dark.raised, borderColor: dark.fieldBorder, color: dark.text } : null,
          trailing ? { paddingRight: space[8] * 2 } : null,
        ]}
        {...rest}
      />
      {trailing ? <View style={{ position: "absolute", top: 0, bottom: 0, right: space[2], justifyContent: "center" }}>{trailing}</View> : null}
      </View>
      {error || hint ? (
        <Text style={[type.small, { color: error ? color.chili : onDark ? dark.muted : color.muted }]}>
          {error ?? hint}
        </Text>
      ) : null}
    </View>
  );
}

// ── sheet ────────────────────────────────────────────────────────────────────

/** Bottom sheet (24 px top radius) over a dimmed screen. */
export function Sheet({ visible, onClose, title, children, footer }: {
  visible: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const { t } = useI18n();
  const [slide] = useState(() => new Animated.Value(0));
  useEffect(() => {
    Animated.timing(slide, { toValue: visible ? 1 : 0, duration: 220, useNativeDriver: true }).start();
  }, [visible, slide]);
  // R64: a sheet is its own window (a Modal): the app root's keyboard padding never reaches it, so on a small phone its field sat
  // under the keyboard (the account's name). It rises by the part of its window the keyboard covers, on both platforms.
  const frame = useRef<ComponentRef<typeof View>>(null);
  const [lift, setLift] = useState(0);
  useEffect(() => {
    const show = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow", (e) => {
      frame.current?.measureInWindow((_x, y, _w, h) => setLift(keyboardOverlap(y, h, e.endCoordinates.screenY)));
    });
    const hide = Keyboard.addListener(Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide", () => setLift(0));
    return () => { show.remove(); hide.remove(); };
  }, []);
  // R66: the sheet's foot clears the navigation bar or a tablet's taskbar (its buttons sat under it), and on a tablet the
  // sheet is a column in the middle, not a band the window's width
  const insets = useSafeAreaInsets();
  const win = useWindowDimensions();
  const side = Math.max(0, (win.width - size.content) / 2);
  return (
    <Modal transparent visible={visible} onRequestClose={onClose} animationType="fade">
      <View ref={frame} collapsable={false} pointerEvents="box-none" style={StyleSheet.absoluteFill}>
      <Pressable style={styles.scrim} onPress={onClose} accessibilityRole="button" accessibilityLabel={t("common.close")} />
      <Animated.View
        accessibilityViewIsModal
        style={[styles.sheet, { bottom: lift, left: side, right: side, paddingBottom: space[6] + (lift ? 0 : insets.bottom), maxHeight: "100%", transform: [{ translateY: slide.interpolate({ inputRange: [0, 1], outputRange: [400, 0] }) }] }]}
      >
        <View style={styles.grabber} />
        <Txt variant="h2" accessibilityRole="header">{title}</Txt>
        {children}
        {footer}
      </Animated.View>
      </View>
    </Modal>
  );
}

// ── tab bar ──────────────────────────────────────────────────────────────────

export interface TabItem {
  key: string;
  label: string;
  icon: (color: string) => ReactNode;
}

/** The floating dark pill: the current tab shows its label on Peacock. */
export function TabBar({ items, current, onSelect, testID = "tab-bar" }: {
  items: TabItem[]; current: string; onSelect: (key: string) => void; testID?: string;
}) {
  return (
    <View testID={testID} collapsable={false} accessibilityRole="tablist" style={styles.tabBar}>
      {items.map((t) => {
        const on = t.key === current;
        return (
          <Pressable
            key={t.key}
            testID={`tab-${t.key}`}
            accessibilityRole="tab"
            accessibilityLabel={t.label}
            accessibilityState={{ selected: on }}
            onPress={() => onSelect(t.key)}
            style={[styles.tab, on && styles.tabOn]}
          >
            {t.icon(on ? color.white : color.lineStrong)}
            {on ? <Text numberOfLines={1} maxFontSizeMultiplier={CONTROL_FONT_SCALE} style={[type.label, { color: color.white }]}>{t.label}</Text> : null}
          </Pressable>
        );
      })}
    </View>
  );
}

/**
 * The rail's width: wider at large text, as its labels grow (up to their 1.5x cap), so a label like "Earnings" or "Account" keeps
 * its word whole (R67: at text 2.0 they broke as "Earni ngs"). Screens that share the window with the rail subtract this.
 */
export function railWidth(): number {
  return Math.round(size.navRail * Math.max(1, fontScale(DENSE_FONT_SCALE)));
}

/** The colours of a NavRail: the customer's light rail and the rider's dark one. */
export interface NavRailTone { bg: string; border: string; pill: string; activeFg: string; inactiveFg: string; activeLabel: string; inactiveLabel: string }

/** R67: the side navigation rail for medium and expanded windows (the floating TabBar is for phones). Same testIDs as the bars. */
export function NavRail({ items, current, onSelect, tone, testID = "nav-rail" }: {
  items: TabItem[]; current: string; onSelect: (key: string) => void; tone: NavRailTone; testID?: string;
}) {
  const insets = useSafeAreaInsets();
  const railW = railWidth();
  return (
    <View testID={testID} collapsable={false} accessibilityRole="tablist"
      style={[styles.rail, { width: railW + insets.left, paddingLeft: insets.left, backgroundColor: tone.bg, borderRightColor: tone.border }]}>
      {/* R67: a short window (a tablet on its side with the keyboard up) scrolls the items instead of cutting the last one */}
      <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={[styles.railItems, { paddingTop: insets.top + space[4], paddingBottom: insets.bottom + space[4] }]}>
      {items.map((t) => {
        const on = t.key === current;
        return (
          <Pressable key={t.key} testID={`tab-${t.key}`} accessibilityRole="tab" accessibilityLabel={t.label} accessibilityState={{ selected: on }}
            onPress={() => onSelect(t.key)} style={[styles.railItem, { width: railW - space[2] }, on && { backgroundColor: tone.pill }]}>
            {t.icon(on ? tone.activeFg : tone.inactiveFg)}
            <Text numberOfLines={2} maxFontSizeMultiplier={DENSE_FONT_SCALE} style={[type.small, { color: on ? tone.activeLabel : tone.inactiveLabel, textAlign: "center" }]}>{t.label}</Text>
          </Pressable>
        );
      })}
      </ScrollView>
    </View>
  );
}

// ── logo ─────────────────────────────────────────────────────────────────────

export function LogoMark({ size = 40, tone = "teal" }: { size?: number; tone?: "teal" | "white" }) {
  const stroke = tone === "white" ? color.white : color.peacock;
  const steam = tone === "white" ? color.kesarBright : color.kesar;
  return (
    <Svg width={size} height={size} viewBox="0 0 40 40" accessibilityLabel="BhojanGo" accessible>
      <Rect width="40" height="40" fill="transparent" />
      <Path d="M11 5.5v24" stroke={stroke} strokeWidth={5} strokeLinecap="round" fill="none" />
      <Circle cx="20.5" cy="25" r="8.5" fill="none" stroke={stroke} strokeWidth={5} />
      <Path d="M18.5 13.5c-1.6-1.8 1.6-3.4 0-5.6M24.5 13.5c-1.6-1.8 1.6-3.4 0-5.6" stroke={steam} strokeWidth={2.2} strokeLinecap="round" fill="none" />
    </Svg>
  );
}

// The fair bill's rows: label, who gets it (a caption), amount (tabular figures).
const text = textStyles({
  billLabel: ["small", { flex: 1, color: color.kohl }],
  payee: ["small", { color: color.muted }], // R38: under the label; not the uppercase caption: the wordmark reads "BhojanGo" (R12)
  billAmount: ["small", { color: color.kohl, textAlign: "right", fontVariant: ["tabular-nums"] }],
});

const styles = StyleSheet.create({
  rail: { borderRightWidth: 1 },
  railItems: { alignItems: "center", gap: space[2] },
  railItem: { minHeight: touch.min, paddingVertical: space[2], paddingHorizontal: space[1], borderRadius: radius.card, alignItems: "center", justifyContent: "center", gap: space[1] },
  button: {
    minHeight: touch.min, borderRadius: radius.pill, borderWidth: 1.5, paddingHorizontal: space[6],
    flexDirection: "row", alignItems: "center", justifyContent: "center", gap: space[2],
  },
  chip: {
    minHeight: touch.min, borderRadius: radius.chip, borderWidth: 1, borderColor: color.line, backgroundColor: color.white,
    paddingHorizontal: space[3], flexDirection: "row", alignItems: "center", gap: space[2],
  },
  count: { minWidth: size.badge, minHeight: size.badge, borderRadius: radius.pill, backgroundColor: color.kesar, alignItems: "center", justifyContent: "center", paddingHorizontal: space[1] },
  segmented: { flexDirection: "row", padding: space[1], borderRadius: radius.pill, backgroundColor: color.porcelain },
  segment: { flex: 1, minHeight: touch.min, borderRadius: radius.pill, alignItems: "center", justifyContent: "center" },
  card: { backgroundColor: color.white, borderRadius: radius.card, overflow: "hidden" },
  billHead: { flexDirection: "row", flexWrap: "wrap", columnGap: space[3], justifyContent: "space-between", alignItems: "baseline", marginBottom: space[3] }, // wraps at the largest font (R9)
  billRow: { flexDirection: "row", alignItems: "flex-start", gap: space[3], paddingVertical: space[1] },
  billTotal: {
    marginTop: space[3], paddingTop: space[3], borderTopWidth: 1.5, borderStyle: "dashed", borderTopColor: color.lineStrong,
    flexDirection: "row", justifyContent: "space-between",
  },
  pill: { minHeight: size.iconLg, borderRadius: radius.pill, paddingHorizontal: space[3], borderWidth: 1, alignSelf: "flex-start", justifyContent: "center" },
  input: {
    height: touch.primary, borderRadius: radius.card, borderWidth: 1.5, borderColor: color.fieldBorder,
    backgroundColor: color.white, paddingHorizontal: space[4], color: color.kohl,
  },
  scrim: { flex: 1, backgroundColor: color.scrim },
  sheet: {
    position: "absolute", left: 0, right: 0, bottom: 0, backgroundColor: color.white,
    borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet, padding: space[6], gap: space[4], ...elevation.sheet,
  },
  grabber: { alignSelf: "center", width: size.avatar, height: size.tick, borderRadius: space[1], backgroundColor: color.lineStrong },
  tabBar: {
    flexDirection: "row", alignItems: "center", gap: space[1], height: TAB_BAR_HEIGHT, paddingHorizontal: space[2], // fixed-ok: tabBarClearance() is computed from it; the labels are capped
    borderRadius: radius.pill, backgroundColor: color.kohl, alignSelf: "center", ...elevation.bar,
  },
  tab: { minHeight: touch.min, minWidth: touch.min, borderRadius: radius.pill, alignItems: "center", justifyContent: "center", flexDirection: "row", gap: space[2] },
  tabOn: { backgroundColor: color.peacock, paddingHorizontal: space[5] },
});
