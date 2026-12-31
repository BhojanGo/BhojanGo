// The type scale for the Expo apps: the ONLY font sizes allowed.
// This is the token file: the one place in the apps where a number may be a
// font size (the bhojango-native/no-raw-font-size lint rule exempts it).
//
// THE TYPE SCALE (round 66: fluid, mobile-validation.md "The type scale"), in dp, growing with the screen:
//   each role is `min` on a 360 dp screen and `max` from 840 dp up, linear between (rounded to 0.5 dp), measured on the
//   window's shorter side: Page title 22→30 bold (display, h1) · Section heading 18→24 semibold (h2) · Card title 16→20
//   semibold (h3) · Body 15→17 (body), 15.5→18 (bodyLg) · Secondary / price 14→16 (label semibold, small regular) ·
//   Caption 12→14 (uppercase badges). So a small phone, a Pixel 8 Pro, a foldable and a tablet each read a size of their own.
// Growth with the Android text-size setting (Text keeps allowFontScaling on; each role carries its cap, applied by
// the Text component in ./text.tsx as maxFontSizeMultiplier):
//   body and secondary up to 2.0x; page titles, section headings and card titles capped at 1.3x;
//   buttons, chips, tab bar and search hint (they pass CONTROL_FONT_SCALE = DENSE_FONT_SCALE) and captions capped at 1.5x.
// Text is NEVER shrunk to fit: no adjustsFontSizeToFit, no minimumFontScale (the
// bhojango-native/no-shrink-text lint rule fails on them); layouts wrap instead.
// Weights: display/h1/caption 700, h2/h3/label 600, body/bodyLg/small 400. Inter
// for Latin; Noto Sans <script> for every role when the UI language is written
// in an Indian script (React Native picks one face per Text, so the face follows
// the language; see setTypeScript, called by I18nProvider).
//
//   <Text style={[type.body, { color: color.muted }]}>…</Text>
//   <Text style={[type.h3, num]}>{money(total)}</Text>      tabular figures for amounts
//   <T variant="label">…</T>                                  the same, as a component
//   const s = textStyles({ name: ["h3", { color: color.kohl }] });   StyleSheet-like, language-aware
//
// Pure TypeScript (no react-native import at runtime) so node --test can load it.
import { appFluid, appTypeScale } from "@bhojango/ui/tokens";
import type { TextStyle } from "react-native";

export type TypeRole = "display" | "h1" | "h2" | "h3" | "bodyLg" | "body" | "label" | "small" | "caption";
export type Script = "latin" | "devanagari" | "telugu" | "tamil" | "kannada" | "bengali";
type Weight = "400" | "600" | "700";

interface Spec { min: number; max: number; weight: Weight; lineHeight: number; tracking: number; cap: number; upper?: boolean }

/** R66: the fluid curve (dp, the window's shorter side): every role is its min at minWidth and its max from maxWidth up. R75: the numbers live in @bhojango/ui/tokens. */
export const FLUID = Object.freeze({ ...appFluid });

/** The scale (sizes and tracking in dp): min on a 360 dp screen, max from 840 dp, linear between (sizeAt). One source: tokens.appTypeScale. */
export const TYPE_SCALE: Readonly<Record<TypeRole, Spec>> = appTypeScale as Record<TypeRole, Spec>;

export const TYPE_ROLES = Object.keys(TYPE_SCALE) as TypeRole[];

/** Each role's [min, max] in dp (what the font audit and the lint rule check against). */
export const TYPE_RANGES: Readonly<Record<TypeRole, readonly [number, number]>> = Object.freeze(
  Object.fromEntries(TYPE_ROLES.map((r) => [r, Object.freeze([TYPE_SCALE[r].min, TYPE_SCALE[r].max] as const)])) as Record<TypeRole, readonly [number, number]>,
);

/** The smallest size in the scale (caption, 12). */
export const MIN_READABLE = TYPE_SCALE.caption.min;

/** maxFontSizeMultiplier for buttons, chips, the tab bar, the search hint and side rails: the phone's font setting still applies, capped at 1.5. */
export const DENSE_FONT_SCALE = 1.5;
export const CONTROL_FONT_SCALE = DENSE_FONT_SCALE;
/** Page titles, section headings and card titles. */
export const HEADING_FONT_SCALE = 1.3;
/** Body and secondary text. */
export const BODY_FONT_SCALE = 2;

/** The font-setting cap for a rendered size on a screen of this width (the Text component's default maxFontSizeMultiplier). */
export function capForSize(size: number | undefined, width: number = currentWidth): number {
  if (size == null) return BODY_FONT_SCALE;
  for (const r of TYPE_ROLES) if (sizeAt(r, width) === size) return TYPE_SCALE[r].cap;
  return size >= 18 ? HEADING_FONT_SCALE : BODY_FONT_SCALE; // kitchen floors and other large figures
}

/** Smallest line height / font size for text in an Indian script (tall matras above and below the line). */
export const INDIC_MIN_RATIO = 1.55;
/** Smallest line height / font size for any sized text with no line height of its own. */
export const DEFAULT_LINE_RATIO = 1.4;

/** The line-height ratio of a role in a script: the role's own for Latin, 0.2 more (at least INDIC_MIN_RATIO) for Indian scripts. */
export function lineRatioFor(role: TypeRole, script: Script = "latin"): number {
  const r = TYPE_SCALE[role].lineHeight;
  return script === "latin" ? r : Math.max(r + 0.2, INDIC_MIN_RATIO);
}

/**
 * R61: the size and line height a Text really gets. The Text component turns RN's own font scaling off and does the sum
 * itself, so the line box is always `ratio x the scaled font size` and can never be shorter than its glyphs (RN scales a fixed
 * lineHeight by the whole text-size setting while maxFontSizeMultiplier caps only the glyphs: capped headings, Indic names and
 * code digits lost their descenders). scale = the phone's text-size setting, capped at the role's cap.
 * @param ratio the line height / font size the style asked for (undefined: DEFAULT_LINE_RATIO, or INDIC_MIN_RATIO in an Indian script)
 */
export function scaledText(size: number, ratio: number | undefined, fontScale: number, cap: number | undefined, script: Script = "latin"): { fontSize: number; lineHeight: number } {
  const scale = Math.max(1, Math.min(Number.isFinite(fontScale) ? fontScale : 1, cap ?? BODY_FONT_SCALE));
  const fontSize = size * scale;
  const floor = script === "latin" ? DEFAULT_LINE_RATIO : INDIC_MIN_RATIO;
  const r = Math.max(ratio ?? floor, floor);
  return { fontSize, lineHeight: Math.ceil(fontSize * r) };
}

/** Where a screen of this width (dp) sits on the fluid curve: 0 at FLUID.minWidth or less, 1 at FLUID.maxWidth or more. */
export function fluidT(width: number): number {
  return Math.min(1, Math.max(0, (width - FLUID.minWidth) / (FLUID.maxWidth - FLUID.minWidth)));
}

/** min → max along the fluid curve at this width, rounded to `step` (0.5 dp for type, 1 dp for spacing and sizes). */
export function fluid(min: number, max: number, width: number = currentWidth, step = 1): number {
  return Math.round((min + (max - min) * fluidT(width)) / step) * step;
}

/** The size of a role on a screen of this width (dp, the shorter side): min at 360, max from 840, linear between, to 0.5 dp. */
export function sizeAt(role: TypeRole, width: number): number {
  const s = TYPE_SCALE[role];
  return fluid(s.min, s.max, width, 0.5);
}

// Loaded faces (useBrandFonts, loadScriptFonts). Android ignores fontWeight for custom fonts, so every weight is its own family.
const LATIN = { "400": "Inter_400Regular", "600": "Inter_600SemiBold", "700": "Inter_700Bold" } as const;
const NOTO: Record<Exclude<Script, "latin">, string> = {
  devanagari: "NotoSansDevanagari", telugu: "NotoSansTelugu", tamil: "NotoSansTamil", kannada: "NotoSansKannada", bengali: "NotoSansBengali",
};
const SUFFIX: Record<Weight, string> = { "400": "_400Regular", "600": "_600SemiBold", "700": "_700Bold" };

/** The font family for a weight in a script ("NotoSansTelugu_600SemiBold"). One family for every role. */
export function familyFor(script: Script, weight: Weight): string {
  if (script === "latin") return LATIN[weight];
  return NOTO[script] + SUFFIX[weight];
}

/** The script a UI language is written in (Marathi and Hindi share Devanagari). */
export function scriptFor(language: string | null | undefined): Script {
  switch ((language ?? "").toLowerCase().split(/[-_]/)[0]) {
    case "hi": case "mr": case "ne": return "devanagari";
    case "te": return "telugu";
    case "ta": return "tamil";
    case "kn": return "kannada";
    case "bn": return "bengali";
    default: return "latin";
  }
}

/** The text style for a role in a script on a screen of this width: size, line height, the face for the weight, caption's uppercase. */
export function typeStyleFor(role: TypeRole, script: Script = "latin", width: number = FLUID.minWidth): TextStyle {
  const s = TYPE_SCALE[role];
  const latin = script === "latin";
  const size = sizeAt(role, width);
  // Indian scripts have tall ascenders and descenders (matras): give them more leading and no negative tracking.
  const lh = lineRatioFor(role, script);
  return {
    fontFamily: familyFor(script, s.weight),
    fontSize: size,
    lineHeight: Math.round(size * lh),
    // Tracking only for Latin: letter spacing breaks Indic conjuncts.
    ...(latin && s.tracking ? { letterSpacing: s.tracking } : {}),
    ...(s.upper ? { textTransform: "uppercase" as const } : {}),
  };
}

const cache = new Map<string, Readonly<Record<TypeRole, TextStyle>>>();
function stylesFor(script: Script, width: number): Readonly<Record<TypeRole, TextStyle>> {
  const key = `${script}|${width}`;
  let s = cache.get(key);
  if (!s) {
    s = Object.freeze(Object.fromEntries(TYPE_ROLES.map((r) => [r, Object.freeze(typeStyleFor(r, script, width))])) as Record<TypeRole, TextStyle>);
    cache.set(key, s);
  }
  return s;
}

let current: Script = "latin";

/** The script whose faces the tokens use (I18nProvider sets it once the language's fonts are loaded). */
export function setTypeScript(script: Script): void {
  current = script;
}
export function typeScript(): Script {
  return current;
}

let currentWidth: number = FLUID.minWidth;

/**
 * The screen size the tokens scale to: the shorter side of the window in dp
 * (useBrandFonts sets it from useWindowDimensions before the app draws).
 * Rounded to whole dp so the style caches stay small.
 */
export function setTypeWidth(width: number): void {
  if (Number.isFinite(width) && width > 0) currentWidth = Math.round(width);
}
/** R80: the window's height (dp). A window on its side with little height (a 7" tablet on its side: 1130 x 600 dp) scales the
 *  kitchen's text down a little (kitchenRoom), so an order card's text fits its column and Accept stays on screen. */
let currentHeight = 0;
export function setTypeHeight(height: number): void {
  if (Number.isFinite(height) && height > 0) currentHeight = Math.round(height);
}
/** R80: the kitchen text's share for a window this tall: 1 from KITCHEN_ROOM.full dp up, down to KITCHEN_ROOM.least at
 *  KITCHEN_ROOM.short dp or less (straight in between). 0 or unknown: 1. */
export const KITCHEN_ROOM = Object.freeze({ full: 720, short: 540, least: 0.8 });
export function kitchenRoom(height: number = currentHeight): number {
  if (!(height > 0) || height >= KITCHEN_ROOM.full) return 1;
  if (height <= KITCHEN_ROOM.short) return KITCHEN_ROOM.least;
  return KITCHEN_ROOM.least + (1 - KITCHEN_ROOM.least) * (height - KITCHEN_ROOM.short) / (KITCHEN_ROOM.full - KITCHEN_ROOM.short);
}
export function typeWidth(): number {
  return currentWidth;
}
/** A tablet (shorter side >= 600 dp). Layout reads the window's class instead (useWindowClass in ./responsive). */
export function isTablet(): boolean {
  return currentWidth >= 600;
}

// ── font audit (dev only) ────────────────────────────────────────────────────
// EXPO_PUBLIC_FONT_AUDIT=1 records every token (role and size) read while a screen
// renders and logs "FONT_AUDIT <route> <role:size,...>", e.g.
//   FONT_AUDIT /orders caption:12,small:13.1,label:14.1,h3:17.3,h1:28.6
// (see tools/mobile/font_sizes.py, which checks each size is in its role's range). Expo
// inlines EXPO_PUBLIC_* at build time, so with the flag off this is `false` and
// the recording branch is dead code.
const AUDIT = process.env.EXPO_PUBLIC_FONT_AUDIT === "1"; // written out in full so Expo inlines it
let auditRoute = "/";
let auditSizes = new Set<string>();
let auditTimer: ReturnType<typeof setTimeout> | null = null;
let auditLast = "";

function auditFlush() {
  auditTimer = null;
  const bySize = (a: string, b: string) => parseFloat(a.split(":")[1] ?? "0") - parseFloat(b.split(":")[1] ?? "0");
  const line = `FONT_AUDIT ${auditRoute} ${[...auditSizes].sort(bySize).join(",")}`;
  if (line !== auditLast) {
    auditLast = line;
    console.log(line);
  }
}

/** Record a rendered role and size (called by the tokens' getters when the audit is on). */
export function auditSize(role: TypeRole, size: number | undefined): void {
  if (!AUDIT || size == null) return;
  auditSizes.add(`${role}:${size}`);
  if (!auditTimer) auditTimer = setTimeout(auditFlush, 800);
}

/** The route now on screen (useFontAudit in each app's root layout). Starts a new size list. */
export function setAuditRoute(route: string): void {
  if (!AUDIT || route === auditRoute) return;
  if (auditTimer) clearTimeout(auditTimer);
  if (auditSizes.size) auditFlush();
  auditRoute = route;
  auditSizes = new Set();
  auditLast = "";
}

export const fontAuditEnabled = AUDIT;

// ── the tokens ──────────────────────────────────────────────────────────────

/**
 * type.display … type.caption: read at render, so they follow the language's face.
 * Don't spread them into StyleSheet.create (that freezes the face at import);
 * use them inline or through textStyles().
 */
export const type: Readonly<Record<TypeRole, TextStyle>> = Object.defineProperties(
  {} as Record<TypeRole, TextStyle>,
  Object.fromEntries(TYPE_ROLES.map((r) => [r, {
    enumerable: true,
    get: () => {
      const s = stylesFor(current, currentWidth)[r];
      if (AUDIT) auditSize(r, s.fontSize);
      return s;
    },
  }])),
);

/** Tabular figures for amounts (money, totals, prices, counts in columns): style={[type.label, num]}. */
export const num: TextStyle = Object.freeze({ fontVariant: ["tabular-nums"] as TextStyle["fontVariant"] });

/**
 * A StyleSheet-like set of text styles that follow the language's face:
 *   const s = textStyles({ title: ["h3", { color: color.kohl }], amount: ["label", num] });
 *   <Text style={s.title}>…</Text>
 * Each entry is a role plus extra (non-size) style; the result is cached per script and screen size.
 */
export function textStyles<K extends string>(defs: Record<K, readonly [TypeRole, TextStyle?]>): Readonly<Record<K, TextStyle>>;
/** The same, added to other (view) styles: textStyles(StyleSheet.create({ card: {...} }), { title: ["h3"] }). */
export function textStyles<B extends object, K extends string>(base: B, defs: Record<K, readonly [TypeRole, TextStyle?]>): Readonly<B & Record<K, TextStyle>>;
export function textStyles(a: object, b?: Record<string, readonly [TypeRole, TextStyle?]>): object {
  const views = b ? a : {};
  const defs = (b ?? a) as Record<string, readonly [TypeRole, TextStyle?]>;
  const built = new Map<string, Record<string, TextStyle>>();
  const resolve = (): Record<string, TextStyle> => {
    const key = `${current}|${currentWidth}`;
    let styles = built.get(key);
    if (!styles) {
      const roles = stylesFor(current, currentWidth);
      styles = Object.fromEntries(Object.entries(defs).map(([k, [role, extra]]) => [k, Object.freeze({ ...roles[role], ...(extra ?? {}) })]));
      built.set(key, styles);
    }
    return styles;
  };
  return Object.defineProperties({ ...views }, Object.fromEntries(Object.keys(defs).map((k) => [k, {
    enumerable: true,
    get: () => {
      const s = resolve()[k] as TextStyle;
      if (AUDIT) auditSize(defs[k]![0], s.fontSize);
      return s;
    },
  }])));
}

/**
 * R54 (the r53 review: a kitchen reads its tablet from across the counter): the kitchen's sizes are
 * the scale's roles with a floor, in dp. The board's text is never under KITCHEN_FLOOR.text, and an
 * order's number, items and countdown never under KITCHEN_FLOOR.big, whatever the tablet's size.
 */
export const KITCHEN_FLOOR = Object.freeze({ text: 18, big: 24, huge: 40 });

/** A role at least `floor` dp on a 360 dp phone, 1.2x the floor from 840 dp (its line height follows the size). `cap` (R83, the
 *  board's order cards): never over the role's tablet size on the fluid scale (TYPE_SCALE max): over it, a 7" tablet on its side
 *  cut a card's status line and its second button at the column's foot. */
export function kitchenStyleFor(role: TypeRole, floor: number, script: Script = "latin", width: number = FLUID.minWidth, room = 1, cap = false): TextStyle {
  const s = typeStyleFor(role, script, width);
  // R66: the floor itself follows the fluid curve (1.2x from 840 dp): a tablet's kitchen text was the small phone's size.
  // R80: a short window (room < 1, kitchenRoom) takes a share of it, never under the readable minimum.
  const base = Math.max(fluid(floor, floor * 1.2, width, 0.5), s.fontSize as number);
  const size = Math.max(MIN_READABLE, Math.round((cap ? Math.min(base, TYPE_SCALE[role].max) : base) * room * 2) / 2);
  const lh = lineRatioFor(role, script);
  return { ...s, fontSize: size, lineHeight: Math.round(size * lh) };
}

/**
 * textStyles() for the kitchen tablet: each entry is a role, its floor (KITCHEN_FLOOR) and extra style:
 *   const k = kitchenStyles({ body: ["bodyLg", KITCHEN_FLOOR.text], code: ["h2", KITCHEN_FLOOR.big] });
 */
export function kitchenStyles<K extends string>(defs: Record<K, readonly [TypeRole, number, TextStyle?]>, opts: { cap?: boolean } = {}): Readonly<Record<K, TextStyle>> {
  const built = new Map<string, Record<string, TextStyle>>();
  const resolve = (): Record<string, TextStyle> => {
    const room = kitchenRoom();
    const key = `${current}|${currentWidth}|${room}`;
    let styles = built.get(key);
    if (!styles) {
      styles = Object.fromEntries(Object.entries(defs as Record<string, readonly [TypeRole, number, TextStyle?]>).map(([k, [role, floor, extra]]) =>
        [k, Object.freeze({ ...kitchenStyleFor(role, floor, current, currentWidth, room, opts.cap), ...(extra ?? {}) })]));
      built.set(key, styles);
    }
    return styles;
  };
  return Object.defineProperties({}, Object.fromEntries(Object.keys(defs).map((k) => [k, {
    enumerable: true,
    get: () => resolve()[k] as TextStyle,
  }]))) as Readonly<Record<K, TextStyle>>;
}

/**
 * Text styles for a TextInput: the role without its line height (an input centres
 * its one line itself; a line height pushes the text off centre on Android).
 *   <TextInput style={[field.body, s.input]} />
 */
export const field = textStyles({
  body: ["body", { lineHeight: undefined }],
  bodyLg: ["bodyLg", { lineHeight: undefined }],
  h3: ["h3", { lineHeight: undefined }],
  h2: ["h2", { lineHeight: undefined }],
  h1: ["h1", { lineHeight: undefined }],
});

/** The family alone for a weight (nested emphasis inside a token-styled Text): <Text style={face("700")}>. */
export function face(weight: Weight = "400"): TextStyle {
  return { fontFamily: familyFor(current, weight) };
}
