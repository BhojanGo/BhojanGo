// Tailwind preset from the design tokens: `presets: [require("@bhojango/ui/tailwind-preset")]`.
const { color, dark, radius, shadow, font, fluid, typeScale: webTypeScale, adminTypeScale, layout, fluidSpace, sizes } = require("./tokens");

// Inter is self-hosted (apps/*/src/app/fonts.ts imports @fontsource-variable/inter,
// whose @font-face family is "Inter Variable"); "Inter Fallback" is a local face
// with Inter's metrics so the swap does not move the layout. Indian scripts fall
// back to Noto Sans <script>; next/font sets the variables, the names after the
// comma cover a page without them.
const scripts = [
  ["--font-deva", font.scripts.devanagari],
  ["--font-telu", font.scripts.telugu],
  ["--font-taml", font.scripts.tamil],
  ["--font-knda", font.scripts.kannada],
  ["--font-beng", font.scripts.bengali],
].map(([v, name]) => `var(${v}, '${name}')`);

const text = ["'Inter Variable'", `'${font.text}'`, "'Inter Fallback'", ...scripts, "system-ui", "sans-serif"];

const rem = (px) => `${+(px / 16).toFixed(4)}rem`;

/**
 * A fluid size: min px at a 360 px viewport, max px at 1440 px, linear between.
 * In rem so a reader's own default font size still scales it.
 */
function fluidSize(min, max) {
  if (min === max) return rem(min);
  const slope = (max - min) / (fluid.maxWidth - fluid.minWidth); // px per px of viewport
  const intercept = min - slope * fluid.minWidth;
  return `clamp(${rem(min)}, ${rem(intercept)} + ${+(slope * 100).toFixed(4)}vw, ${rem(max)})`;
}

/**
 * The type scale as one class per role: text-display, text-h1, text-h2, text-h3,
 * text-body-lg, text-body, text-label, text-small, text-caption. Each sets a fluid
 * size (clamp between 360 and 1440 px), line height, weight and tracking.
 * Components layer, so a utility (font-bold for an active tab, leading-none in a
 * pill) still wins; colours stay separate (text-kohl, text-muted ...).
 * These are the only font sizes allowed: eslint rule bhojango/no-raw-font-size.
 */
/**
 * R55: the admin console has no text under 14 px at any width (the uppercase caption included). R75: the website's own
 * scale starts at 14 (small), so only the caption differs.
 */
const ADMIN_FLOOR = 14;

function typeScale_({ floor = 0, scale = webTypeScale } = {}) {
  return function typeScalePlugin({ addBase, addComponents }) {
  const rules = {};
  for (const [role, t] of Object.entries(scale)) {
    const min = Math.max(t.min, floor);
    const max = Math.max(t.max, floor);
    const rule = {
      fontSize: fluidSize(min, max),
      lineHeight: String(t.lineHeight),
      fontWeight: t.weight,
      letterSpacing: t.trackingEm ? `${t.trackingEm}em` : t.tracking ? `${t.tracking}px` : "normal",
    };
    if (t.uppercase) rule.textTransform = "uppercase";
    rules[`.text-${role}`] = rule;
  }
  addComponents(rules);
  // Text without a role class reads as body.
  addBase({
    body: { fontSize: fluidSize(scale.body.min, scale.body.max), lineHeight: String(scale.body.lineHeight) },
    "@font-face": {
      fontFamily: "'Inter Fallback'",
      src: "local('Arial')",
      ascentOverride: "90.44%",
      descentOverride: "22.52%",
      lineGapOverride: "0%",
      sizeAdjust: "107.12%",
    },
  });
  };
}
const typeScalePlugin = typeScale_();

/**
 * Page layout helpers (web and admin):
 *   .container-page  content at most 1200 px wide, centred, gutters 16 / 32 / 48 px
 *                    (phone / from 768 px / from 1024 px)
 *   .section-page    vertical rhythm between page sections: 24 px on a phone, fluid to 48 px (layout.section)
 *   .section-page-tight  half of that (sections that sit close, e.g. under a hero)
 *   .bleed-page      a phone's sideways-scrolling row out to the screen edges (gutter in px; none from 768 px)
 * The React versions are Container and Section in @bhojango/ui.
 */
function layoutPlugin({ addComponents }) {
  const { maxWidth, gutter } = layout.page;
  const { phone, desktop } = layout.section;
  addComponents({
    ".container-page": {
      width: "100%",
      maxWidth: `${maxWidth + 2 * gutter.desktop}px`,
      marginLeft: "auto",
      marginRight: "auto",
      paddingLeft: `${gutter.phone}px`,
      paddingRight: `${gutter.phone}px`,
      "@media (min-width: 768px)": { paddingLeft: `${gutter.tablet}px`, paddingRight: `${gutter.tablet}px` },
      "@media (min-width: 1024px)": { paddingLeft: `${gutter.desktop}px`, paddingRight: `${gutter.desktop}px` },
    },
    ".section-page": {
      paddingTop: fluidSize(phone, desktop),
      paddingBottom: fluidSize(phone, desktop),
    },
    ".section-page-tight": {
      paddingTop: fluidSize(phone / 2, desktop / 2),
      paddingBottom: fluidSize(phone / 2, desktop / 2),
    },
    // R80: a phone's sideways-scrolling row (chips, tabs) runs to the screen's edges: out by exactly the page gutter, and
    // padded back in. In px like the gutter: "-mx-4 px-4" is in rem and at text 200% bled 16 px past the window.
    ".bleed-page": {
      marginLeft: `-${gutter.phone}px`,
      marginRight: `-${gutter.phone}px`,
      paddingLeft: `${gutter.phone}px`,
      paddingRight: `${gutter.phone}px`,
      "@media (min-width: 768px)": { marginLeft: "0", marginRight: "0", paddingLeft: "0", paddingRight: "0" },
    },
  });
}

/**
 * R75: one focus indicator per control, for keyboard users only (:focus-visible; a mouse click on a button shows none).
 *   - a field with a border: the border turns Peacock and thickens by 1 px (box-shadow, the same colour: one line, never a
 *     border plus an outline);
 *   - a bare field inside a bordered wrapper (bg-transparent input in a pill or a phone box): the wrapper carries it;
 *   - a button, link, tab or summary: a 2 px Peacock outline 2 px away from its edge.
 */
function focusPlugin({ addBase }) {
  const peacock = color.peacock;
  const bare = ':is(input, textarea, select)[class~="bg-transparent"]';
  addBase({
    ":is(input, textarea, select):focus-visible": { outline: "none", borderColor: peacock, boxShadow: `0 0 0 1px ${peacock}` },
    [`${bare}:focus-visible`]: { boxShadow: "none" },
    [`:has(> ${bare}:focus-visible)`]: { borderColor: peacock, boxShadow: `0 0 0 1px ${peacock}` },
    ":is(button, a, summary, [role=tab], [role=switch], [tabindex]):focus-visible": { outline: `2px solid ${peacock}`, outlineOffset: "2px" },
  });
}

// R66: Tailwind's spacing steps (0.5 … 96, 1 step = 4 px), each fluid from its usual size at 360 px to fluidSpace times it at
// 1440 px: padding, margins, gaps, and the w-/h- steps all grow with the screen. 0 and px stay as they are.
// Every whole step to 100 (400 px), then every 4th to 240 (960 px): a size that is no named token is still a step, never a raw length.
const STEPS = [0.5, 0.75, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 11.5, ...Array.from({ length: 100 }, (_, i) => i + 1), ...Array.from({ length: 35 }, (_, i) => 104 + i * 4)];
const spacing = { 0: "0px", px: "1px", ...Object.fromEntries(STEPS.map((n) => [String(n), fluidSize(n * 4, n * 4 * (n >= 1 ? fluidSpace : 1))])) };
// Named sizes (tokens.js sizes): w-icon, h-tap, min-h-tap-lg, max-w-form, basis-card …
const named = Object.fromEntries(Object.entries(sizes).map(([k, [lo, hi]]) => [k, fluidSize(lo, hi)]));

module.exports = {
  theme: {
    spacing,
    extend: {
      width: named,
      height: named,
      minWidth: named,
      minHeight: named,
      maxHeight: named,
      size: named,
      flexBasis: named,
      colors: {
        peacock: { DEFAULT: color.peacock, deep: color.peacockDeep, tint: color.peacockTint, mist: color.peacockMist },
        kohl: color.kohl,
        kesar: { DEFAULT: color.kesar, bright: color.kesarBright },
        porcelain: color.porcelain,
        line: { DEFAULT: color.line, strong: color.lineStrong, divider: color.divider },
        muted: color.muted,
        faint: color.faint,
        chili: color.chili,
        plate: color.plate,
        night: dark,
      },
      borderRadius: Object.fromEntries(Object.entries(radius).map(([k, v]) => [k, `${v}px`])),
      boxShadow: { float: shadow.float, sheet: shadow.sheet, bar: shadow.bar },
      fontFamily: {
        display: text,
        sans: text,
      },
      maxWidth: { ...spacing, ...named, content: `${layout.page.maxWidth}px`, page: `${layout.page.maxWidth + 2 * layout.page.gutter.desktop}px` },
    },
  },
  plugins: [typeScalePlugin, layoutPlugin, focusPlugin],
};

module.exports.fluidSize = fluidSize;
module.exports.ADMIN_FLOOR = ADMIN_FLOOR;
/** R55: the admin console's preset: the same, with no text under 14 px. */
module.exports.admin = { ...module.exports, plugins: [typeScale_({ floor: ADMIN_FLOOR, scale: adminTypeScale }), layoutPlugin, focusPlugin] };
