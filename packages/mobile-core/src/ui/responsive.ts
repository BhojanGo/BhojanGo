// R66: the responsive system of the three apps (pure TypeScript, so node --test can load it).
// One curve for everything (FLUID in ./type: the window's shorter side, 360 dp → 840 dp): type sizes (./type),
// spacing, card padding, image sizes and tap targets all grow along it, on top of the phone's text-size setting.
// And the screen's class from the window's width (Material window size classes), which decides the layout:
//   compact  < 600 dp    one column (a phone)
//   medium   600–839 dp  wider cards, two-column grids where it helps (a foldable, a tablet upright)
//   expanded ≥ 840 dp    two panes, list + detail (a tablet on its side, a foldable open sideways)
//
// This is the token file for sizes: the one place a number may be a width or a height (the bhojango-native/no-raw-size
// lint rule exempts it). Screens write space[4], touch.min, size.icon, never 16, 48, 24.
import { fluid } from "./type";

export type WindowClass = "compact" | "medium" | "expanded";

/** Material's lines between the classes, in dp of window width. */
export const WINDOW_CLASS = Object.freeze({ medium: 600, expanded: 840 });

/** The class of a window this wide (dp). */
export function windowClassFor(width: number): WindowClass {
  return width >= WINDOW_CLASS.expanded ? "expanded" : width >= WINDOW_CLASS.medium ? "medium" : "compact";
}

/** Grid columns for a class: one on a phone, two on medium, `expanded` (default 3) on expanded. */
export function columnsFor(cls: WindowClass, expanded = 3): number {
  return cls === "compact" ? 1 : cls === "medium" ? 2 : expanded;
}

/** A getter object: each key is min → max along the curve at the current screen size, read when used. */
function fluidTokens<K extends string | number>(spec: Record<K, readonly [number, number]>): Readonly<Record<K, number>> {
  return Object.freeze(Object.defineProperties({} as Record<K, number>, Object.fromEntries(
    (Object.keys(spec) as K[]).map((k) => [k, { enumerable: true, get: () => fluid(spec[k][0], spec[k][1]) }]),
  ))) as Readonly<Record<K, number>>;
}

/**
 * The 4-point spacing grid (space[1..12] = 4 8 12 16 20 24 32 48 on a 360 dp phone), growing to 1.5x from 840 dp:
 * card padding space[4] is 16 on a small phone, 24 on a tablet; the screen edge space[5] 20 → 30.
 */
export const SPACE_RANGE = Object.freeze({
  1: [4, 6], 2: [8, 12], 3: [12, 18], 4: [16, 24], 5: [20, 30], 6: [24, 36], 8: [32, 48], 12: [48, 72],
} as const);
export const space = fluidTokens(SPACE_RANGE);

/** Tap targets: 48 any control, 56 primary actions, 64 rider actions on a phone; 8 dp more from 840 dp. */
export const TOUCH_RANGE = Object.freeze({ min: [48, 56], primary: [56, 64], rider: [64, 72] } as const);
export const touch = fluidTokens(TOUCH_RANGE);

/**
 * Named sizes for everything that has a width or a height (icons, pictures, dots, rails, panes, a form's measure):
 * min on a 360 dp phone → max from 840 dp. Add a name here rather than write a number in a screen.
 */
export const SIZE_RANGE = Object.freeze({
  hair: [2, 2], // a rule or a progress track's thickness
  tick: [4, 4], // a bar's thin stripe, a step line
  dotSm: [6, 8], // a status dot inside text
  dot: [8, 10], // a status dot, a pager dot
  dotLg: [10, 12],
  iconXs: [14, 16],
  iconSm: [18, 20], // an icon inside a button or a row
  icon: [20, 24], // a row's icon
  iconMd: [24, 28],
  iconLg: [28, 34],
  iconXl: [32, 40], // an empty state's mark
  badge: [22, 26], // a count bubble
  avatar: [40, 48],
  avatarLg: [56, 72],
  thumb: [64, 88], // a dish or kitchen thumbnail in a row
  thumbLg: [80, 112],
  art: [96, 132], // the plate art on a card
  artLg: [112, 160],
  photo: [118, 168], // a card's photo band
  photoLg: [160, 240], // a menu's banner, a dish's picture
  map: [220, 320], // a map panel's height
  mapLg: [280, 420],
  field: [44, 52], // a text field's height
  keyBox: [48, 64], // one box of a sign-in code
  chipMin: [80, 104], // the narrowest chip or tab
  column: [104, 132], // a table column (an amount, a status)
  columnLg: [160, 200], // a wide column (a name)
  rail: [220, 280], // a side rail (the kitchen's nav)
  navRail: [80, 96], // the slim navigation rail beside the screens on medium and expanded windows (R67)
  railLg: [280, 360], // the list pane beside a detail
  card: [280, 360], // the narrowest card in a grid (the grid fits as many as fit)
  pane: [320, 420], // the narrower pane of two (a cart beside a menu, an offer beside a map)
  form: [480, 560], // a form's measure: inputs never stretch wider
  content: [640, 760], // a text page's measure
  page: [960, 1200], // the widest any screen's content gets
  // customer
  marker: [36, 44], // a map pin
  markerLg: [52, 64], // a map's courier or home marker
  cuisinePhoto: [66, 90], // the picture inside a cuisine circle
  cuisine: [72, 96], // a cuisine circle with its ring
  hero: [284, 380], // a dish's large picture
  sheet: [400, 520], // the tracking sheet over the map
  mapMin: [360, 480], // the tracking map's least height
} as const);
export type SizeName = keyof typeof SIZE_RANGE;
export const size = fluidTokens(SIZE_RANGE);

/**
 * The style of a measure: a form or a text page keeps this width (default size.content) and sits in the middle of a wide
 * screen. For a ScrollView's contentContainerStyle, so the page keeps its measure without another wrapper.
 */
export function measure(width?: number): { width: "100%"; maxWidth: number; alignSelf: "center" } {
  return { width: "100%", maxWidth: width ?? size.content, alignSelf: "center" };
}
