// R59: WCAG 2.x contrast of the design tokens' text / background pairs (AA: 4.5:1 for text, 3:1 for large text and for
// the boundary of a control). Run `node packages/ui/contrast.js` for the table; test/contrast.test.js fails the build
// when a pair under its minimum is used. Pairs are the ones the apps and the website really draw (see tokens.js).
const { color, dark } = require("./tokens.js");

function lin(c) {
  const v = c / 255;
  return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
}
function luminance(hex) {
  const n = parseInt(hex.slice(1), 16);
  return 0.2126 * lin((n >> 16) & 255) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255);
}
/** The contrast ratio of two #RRGGBB colours (1 to 21). */
function ratio(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// [what it is, foreground, background, minimum ratio]. 4.5 text; 3 large text, icons, control boundaries.
const PAIRS = [
  ["body text on white", color.kohl, color.white, 4.5],
  ["body text on porcelain (app ground)", color.kohl, color.porcelain, 4.5],
  ["secondary text on white", color.muted, color.white, 4.5],
  ["secondary text on porcelain", color.muted, color.porcelain, 4.5],
  ["secondary text on the food-image ground", color.muted, color.plate, 4.5],
  ["link / brand text on white", color.peacock, color.white, 4.5],
  ["link / brand text on porcelain", color.peacock, color.porcelain, 4.5],
  ["button label on peacock", color.white, color.peacock, 4.5],
  ["button label on peacockDeep", color.white, color.peacockDeep, 4.5],
  ["selected chip text on peacockTint", color.peacockDeep, color.peacockTint, 4.5],
  ["text on peacockMist", color.peacockDeep, color.peacockMist, 4.5],
  ["secondary text on a peacock ground", color.onPeacock, color.peacock, 4.5],
  ["delivery partner button label on kesarBright", color.kohl, color.kesarBright, 4.5],
  ["error text on white", color.chili, color.white, 4.5],
  ["danger button label on chili", color.white, color.chili, 4.5],
  ["error text on its tint", color.chiliDeep, color.chiliTint, 4.5],
  ["warning text on its tint", color.kesarInk, color.kesarTint, 4.5],
  ["body text on the warning tint", color.kohl, color.kesarTint, 4.5],
  ["the veg mark on white (graphic)", color.veg, color.white, 3],
  ["an input's border on white (control boundary)", color.fieldBorder, color.white, 3],
  ["an input's border on porcelain", color.fieldBorder, color.porcelain, 3],
  ["struck-through price on white (decoration)", color.faint, color.white, 3],
  // the rider app's dark theme
  ["dark: text on ground", dark.text, dark.ground, 4.5],
  ["dark: text on surface", dark.text, dark.surface, 4.5],
  ["dark: secondary text on ground", dark.muted, dark.ground, 4.5],
  ["dark: secondary text on surface", dark.muted, dark.surface, 4.5],
  ["dark: secondary text on raised", dark.muted, dark.raised, 4.5],
  ["dark: link on ground", dark.link, dark.ground, 4.5],
  ["dark: link on raised", dark.link, dark.raised, 4.5],
  ["dark: error text on ground", dark.danger, dark.ground, 4.5],
  ["dark: an input's border on surface (control boundary)", dark.fieldBorder, dark.surface, 3],
  ["dark: an input's border on raised", dark.fieldBorder, dark.raised, 3],
];

function check() {
  return PAIRS.map(([what, fg, bg, min]) => ({ what, fg, bg, min, ratio: ratio(fg, bg), ok: ratio(fg, bg) >= min }));
}

module.exports = { ratio, check, PAIRS };

if (require.main === module) {
  for (const r of check()) console.log(`${r.ok ? "ok  " : "FAIL"} ${r.ratio.toFixed(2).padStart(5)} (min ${r.min})  ${r.what}  ${r.fg} on ${r.bg}`);
  process.exitCode = check().some((r) => !r.ok) ? 1 : 0;
}
