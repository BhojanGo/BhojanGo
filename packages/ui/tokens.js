// BhojanGo design tokens (P16). The one source for web (Tailwind preset), the
// Expo apps (mobile-core) and anything else that draws. Values come from the
// design pack: docs/design/README.md, screens/Main.html and Spacing.html.
// Never use red, orange, green or purple as brand colours.

const color = {
  peacock: "#0B5D66", // brand, actions
  peacockDeep: "#083F46",
  peacockTint: "#DDEBEC",
  peacockMist: "#EFF6F6",
  kohl: "#111418", // text
  kesar: "#D4932A", // seasoning: offers, stars, never a full button
  kesarBright: "#E8A93C", // rider CTA
  porcelain: "#F4F6F6", // app ground
  white: "#FFFFFF",
  line: "#E2E7E8",
  lineStrong: "#C9D3D4",
  fieldBorder: "#7A878A", // R59: an input's edge: 3.7:1 on white (WCAG 1.4.11 asks 3:1; lineStrong is 1.5:1)
  divider: "#EEF1F1",
  muted: "#3D4A4E", // secondary text: 9.4:1 on white, 8.6:1 on porcelain
  faint: "#7A878A", // struck-through prices
  chili: "#B3261E", // alerts only
  plate: "#F6E7CC", // food image ground
  mapGround: "#E9EEEE",
  // Round 58: shades the apps repeated as literals.
  scrim: "rgba(17, 20, 24, 0.4)", // behind a modal sheet
  chiliDeep: "#8C1D18", // reject, non-veg mark, error text on a tint
  chiliTint: "#F8E6E4", // error / paused banner ground
  kesarTint: "#FBF1DC", // warning / changed-price ground
  kesarInk: "#5C4100", // text on kesarTint
  veg: "#2E7D32", // the veg mark
  onPeacock: "#CFE3E5", // secondary text on a peacock ground
};

// Rider app (dark theme).
const dark = {
  ground: "#0C1416",
  surface: "#142225",
  raised: "#1B2C2F",
  line: "#24383B",
  lineStrong: "#2E4447",
  fieldBorder: "#6B8D91", // R59: an input's edge on the dark ground: 4.5:1 on surface
  text: "#F2F5F5",
  muted: "#A9B8BA",
  link: "#7FCFD4",
  danger: "#F2B8B5", // error text on a dark ground
};

// 4-point grid. Names say what they're for (Spacing.html).
const space = {
  1: 4, // icon to label
  2: 8, // label to field, chip gap
  3: 12, // between list cards, heading to content
  4: 16, // card padding (mobile)
  5: 20, // screen edge (phone)
  6: 24, // card padding (tablet, web), group gap
  8: 32, // between sections
  12: 48, // page top (web)
};

// R75: every corner on a page is one of these (rounded-chip ... rounded-hero on the web; radius.* in the apps).
const radius = { chip: 8, field: 12, card: 16, panel: 20, sheet: 24, hero: 32, pill: 999 };

// Minimum touch targets: 48 any control, 56 primary actions, 64 rider actions.
const touch = { min: 48, primary: 56, rider: 64 };

const font = {
  // Inter (OFL), self-hosted: @fontsource-variable/inter on the web and admin,
  // @expo-google-fonts/inter in the apps. One family for every role.
  text: "Inter",
  display: "Inter", // kept for older imports: the same family as text
  // Indian scripts fall back to Noto Sans <script> (Marathi uses Devanagari).
  scripts: {
    devanagari: "Noto Sans Devanagari",
    telugu: "Noto Sans Telugu",
    tamil: "Noto Sans Tamil",
    kannada: "Noto Sans Kannada",
    bengali: "Noto Sans Bengali",
  },
};

// The type scale (Round 8, R75): the ONLY font sizes allowed on the web and admin. Sizes are fluid: `min` px at a
// 360 px wide viewport, `max` px at 1440 px, linear in between (CSS clamp() in rem, so the reader's text size and zoom
// still scale it). R75 web scale: Body 16 · Small 14 · Section heading 22 -> 28 · Page title 26 -> 36 · Hero headline
// 30 -> 44. Headings 1.2 line height, body 1.5. Weights: display/h1/h2 700, h3/label 600, body-lg/body/small 400,
// caption 700. Tracking in px (display -0.8, h1 -0.4), caption 0.06em uppercase.
// caption is for uppercase labels and badges only; nothing readable is under 14.
// Web: Tailwind classes text-display ... text-caption (tailwind-preset.js). The Expo apps have their own, narrower
// curve (appTypeScale below, 360 to 840 dp), read by packages/mobile-core/src/ui/type.ts.
const fluid = { minWidth: 360, maxWidth: 1440 };
const typeScale = {
  display: { min: 30, max: 44, weight: "700", lineHeight: 1.2, tracking: -0.8 }, // hero headline
  h1: { min: 26, max: 36, weight: "700", lineHeight: 1.2, tracking: -0.4 }, // page title
  h2: { min: 22, max: 28, weight: "700", lineHeight: 1.2, tracking: 0 }, // section heading
  h3: { min: 17, max: 20, weight: "600", lineHeight: 1.2, tracking: 0 }, // card title
  "body-lg": { min: 16, max: 18, weight: "400", lineHeight: 1.5, tracking: 0 },
  body: { min: 16, max: 16, weight: "400", lineHeight: 1.5, tracking: 0 },
  label: { min: 14, max: 16, weight: "600", lineHeight: 1.4, tracking: 0 },
  small: { min: 14, max: 14, weight: "400", lineHeight: 1.5, tracking: 0 },
  caption: { min: 12, max: 12, weight: "700", lineHeight: 1.3, tracking: 0, trackingEm: 0.06, uppercase: true }, // fixed: the only size under 14
};

// R75: the admin console is a dense tool: its own compact heading steps from the same roles (page title 20 -> 24, section
// heading 18 -> 20, card title 16 -> 18; body, label, small and caption as on the web, none under 14).
const adminTypeScale = {
  ...typeScale,
  display: { ...typeScale.display, min: 22, max: 24, lineHeight: 1.2 },
  h1: { ...typeScale.h1, min: 20, max: 24 },
  h2: { ...typeScale.h2, min: 18, max: 20 },
  h3: { ...typeScale.h3, min: 16, max: 18 },
  caption: { ...typeScale.caption, min: 14, max: 14 },
};

// R75: the apps' scale (dp), on the window's shorter side: min at 360 dp, max from 840 dp. `cap` is the largest the
// phone's text-size setting may grow the role (maxFontSizeMultiplier). Read by packages/mobile-core/src/ui/type.ts.
const appFluid = { minWidth: 360, maxWidth: 840 };
const appTypeScale = {
  display: { min: 22, max: 30, weight: "700", lineHeight: 1.3, tracking: -0.3, cap: 1.3 },
  h1: { min: 22, max: 30, weight: "700", lineHeight: 1.3, tracking: -0.3, cap: 1.3 },
  h2: { min: 18, max: 24, weight: "600", lineHeight: 1.3, tracking: 0, cap: 1.3 },
  h3: { min: 16, max: 20, weight: "600", lineHeight: 1.35, tracking: 0, cap: 1.3 },
  bodyLg: { min: 15.5, max: 18, weight: "400", lineHeight: 1.5, tracking: 0, cap: 2 },
  body: { min: 15, max: 17, weight: "400", lineHeight: 1.5, tracking: 0, cap: 2 },
  label: { min: 14, max: 16, weight: "600", lineHeight: 1.45, tracking: 0, cap: 2 },
  small: { min: 14, max: 16, weight: "400", lineHeight: 1.45, tracking: 0, cap: 2 },
  caption: { min: 12, max: 14, weight: "700", lineHeight: 1.4, tracking: 0.6, cap: 1.5, upper: true },
};

// R75: emails (inline CSS, no clamp() in mail clients) and PDFs (points) read fixed values from the same file.
// backend/shared/design_tokens.py is generated from this (node packages/ui/scripts/emit-python.js); a test fails when it drifts.
const email = {
  width: 520, // the message column
  padding: 28,
  gutter: 12, // around the column
  radius: radius.card,
  space: { sm: 8, md: 12, lg: 16, xl: 24 }, // gaps between the rows
  size: { brand: 20, title: 24, body: 16, small: 14, caption: 14 },
  lineHeight: 1.5,
};
const pdf = {
  // points
  size: { brand: 18, title: 14, total: 12, body: 10, small: 9 },
  line: { brand: 9, title: 8, body: 5, row: 6 },
  margin: 15,
  amountColumn: 45,
};

// R66: spacing and sizes on the same curve. Every Tailwind spacing step (p-4, gap-6, w-10, h-12 …) is its usual size at a
// 360 px viewport and `fluidSpace` times that at 1440 px, linear between (tailwind-preset.js). Named sizes (w-icon,
// min-h-tap, max-w-form …) are [min px at 360, max px at 1440]: the only widths and heights a page may write besides the
// spacing steps and percentages (eslint bhojango/no-raw-size).
const fluidSpace = 1.125; // R75: was 1.25; compact laptops
const sizes = {
  hair: [2, 2],
  dot: [8, 10],
  "icon-xs": [14, 16],
  "icon-sm": [16, 20],
  icon: [20, 24],
  "icon-lg": [28, 36],
  "icon-xl": [40, 56],
  badge: [22, 26],
  tap: [44, 48], // any control's target
  "tap-lg": [52, 56], // a primary button, a search field
  "tap-xl": [56, 64],
  avatar: [40, 48],
  "avatar-lg": [56, 72],
  thumb: [64, 88],
  "thumb-lg": [72, 104],
  art: [96, 132],
  photo: [120, 200],
  "photo-lg": [180, 320],
  hero: [240, 480],
  column: [104, 140], // a table column (an amount, a status)
  "column-lg": [160, 240], // a wide table column (a name)
  "chip-min": [80, 104],
  menu: [180, 240], // a dropdown's width
  rail: [220, 280], // a side rail
  card: [260, 340], // the narrowest card in a grid
  pane: [320, 420], // the narrower pane of two (a cart beside a menu)
  dialog: [320, 560],
  form: [440, 560], // a form's measure
  measure: [640, 760], // a text page's measure
  legal: [1024, 1024], // the legal pages' frame
  wide: [1440, 1440], // the widest a full-bleed frame gets (the sign-in split)
};

/** A role's size in px at a viewport (or screen) width: min at 360, max at 1440, linear between. */
function fontSizeAt(role, width) {
  const t = typeScale[role];
  const k = Math.min(1, Math.max(0, (width - fluid.minWidth) / (fluid.maxWidth - fluid.minWidth)));
  return t.min + (t.max - t.min) * k;
}

/** Each role's [min, max] in px (what the page checks and the lint rules enforce). */
const fontSizeRanges = Object.fromEntries(Object.entries(typeScale).map(([r, t]) => [r, [t.min, t.max]]));

/** The smallest readable size (small's min, 14); only the uppercase caption is under it. */
const minReadable = typeScale.small.min;

// Legacy app scale, still read by packages/mobile-core until it moves to typeScale.
// Do not use on the web.
const type = {
  hero: { size: 34, weight: "600", tracking: -1, family: "display" },
  h1: { size: 24, weight: "600", tracking: -0.5, family: "display" },
  h2: { size: 22, weight: "600", tracking: -0.4, family: "display" },
  title: { size: 20, weight: "600", tracking: -0.3, family: "display" },
  body: { size: 16, weight: "400", tracking: 0, family: "text" },
  label: { size: 14, weight: "700", tracking: 0, family: "text" },
  small: { size: 13, weight: "400", tracking: 0, family: "text" },
  tag: { size: 11, weight: "700", tracking: 0.4, family: "text" },
  eyebrow: { size: 12, weight: "700", tracking: 1.2, family: "text" },
};

const shadow = {
  float: "0 1px 2px rgba(17, 20, 24, 0.06), 0 8px 24px rgba(17, 20, 24, 0.08)",
  sheet: "0 -8px 40px rgba(17, 20, 24, 0.12)",
  bar: "0 12px 32px rgba(17, 20, 24, 0.28)",
};

const layout = {
  phone: { columns: 4, edge: 20, gap: 12 },
  tablet: { columns: 8, edge: 24, gap: 16 },
  web: { columns: 12, edge: 32, gap: 24, maxWidth: 1200, sideMenu: 248 },
  // Page content (web, admin): at most 1200 px, gutters 16 / 32 / 48 px (phone / tablet from 768 / desktop from 1024).
  page: { maxWidth: 1200, gutter: { phone: 16, tablet: 32, desktop: 48 } },
  // R75: the vertical rhythm between page sections (px): phone -> desktop; a "tight" section is half of that.
  section: { phone: 24, desktop: 48 },
};

module.exports = { color, dark, space, radius, touch, font, fluid, typeScale, adminTypeScale, appFluid, appTypeScale, email, pdf, fontSizeAt, fontSizeRanges, minReadable, type, shadow, layout, fluidSpace, sizes };
