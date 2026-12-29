export declare const color: {
  peacock: string; peacockDeep: string; peacockTint: string; peacockMist: string; kohl: string; kesar: string;
  kesarBright: string; porcelain: string; white: string; line: string; lineStrong: string; fieldBorder: string; divider: string;
  muted: string; faint: string; chili: string; plate: string; mapGround: string;
  scrim: string; chiliDeep: string; chiliTint: string; kesarTint: string; kesarInk: string; veg: string; onPeacock: string;
};
export declare const dark: {
  ground: string; surface: string; raised: string; line: string; lineStrong: string; fieldBorder: string; text: string; muted: string; link: string; danger: string;
};
export declare const space: { 1: 4; 2: 8; 3: 12; 4: 16; 5: 20; 6: 24; 8: 32; 12: 48 };
export declare const radius: { chip: 8; field: 12; card: 16; panel: 20; sheet: 24; hero: 32; pill: 999 };
export declare const touch: { min: 48; primary: 56; rider: 64 };
export declare const font: {
  /** Inter, every role */
  text: string;
  /** the same family as text (older imports) */
  display: string;
  scripts: { devanagari: string; telugu: string; tamil: string; kannada: string; bengali: string };
};
/** The fluid range: sizes run from min at minWidth to max at maxWidth (px on the web, dp in the apps). */
export declare const fluid: { minWidth: 360; maxWidth: 1440 };
export type TypeRole = "display" | "h1" | "h2" | "h3" | "body-lg" | "body" | "label" | "small" | "caption";
export type TypeToken = {
  /** px at a 360 px viewport */
  min: number;
  /** px at a 1440 px viewport */
  max: number;
  weight: "400" | "600" | "700";
  /** unitless multiplier */
  lineHeight: number;
  /** px */
  tracking: number;
  /** em (caption) */
  trackingEm?: number;
  uppercase?: true;
};
export declare const typeScale: Record<TypeRole, TypeToken>;
/** The admin console's scale: the same roles with compact headings (page title at most 24 px). */
export declare const adminTypeScale: Record<TypeRole, TypeToken>;
/** The size of a role in px at a viewport width (min at 360, max at 1440, linear between). */
export declare function fontSizeAt(role: TypeRole, width: number): number;
/** Each role's [min, max] in px. */
export declare const fontSizeRanges: Record<TypeRole, [number, number]>;
/** The smallest readable size (14); only the uppercase caption (12) is under it. */
export declare const minReadable: number;
type Type = { size: number; weight: "400" | "500" | "600" | "700" | "800"; tracking: number; family: "display" | "text" };
export declare const type: Record<"hero" | "h1" | "h2" | "title" | "body" | "label" | "small" | "tag" | "eyebrow", Type>;
export declare const shadow: { float: string; sheet: string; bar: string };
export declare const layout: {
  phone: { columns: number; edge: number; gap: number };
  tablet: { columns: number; edge: number; gap: number };
  web: { columns: number; edge: number; gap: number; maxWidth: number; sideMenu: number };
  page: { maxWidth: number; gutter: { phone: number; tablet: number; desktop: number } };
  section: { phone: number; desktop: number };
};
/** The apps' fluid range (dp, the window's shorter side). */
export declare const appFluid: { minWidth: 360; maxWidth: 840 };
export type AppTypeToken = { min: number; max: number; weight: "400" | "600" | "700"; lineHeight: number; tracking: number; cap: number; upper?: true };
export declare const appTypeScale: Record<"display" | "h1" | "h2" | "h3" | "bodyLg" | "body" | "label" | "small" | "caption", AppTypeToken>;
/** Emails (inline CSS px) and PDFs (pt): fixed values; backend/shared/design_tokens.py is generated from them. */
export declare const email: { width: number; padding: number; gutter: number; radius: number; space: Record<"sm" | "md" | "lg" | "xl", number>; size: Record<"brand" | "title" | "body" | "small" | "caption", number>; lineHeight: number };
export declare const pdf: { size: Record<"brand" | "title" | "total" | "body" | "small", number>; line: Record<"brand" | "title" | "body" | "row", number>; margin: number; amountColumn: number };
