// node --test: the fluid type scale (tokens.js) and the classes the Tailwind preset makes from it.
const { test } = require("node:test");
const assert = require("node:assert/strict");

const { typeScale, fontSizeAt, fontSizeRanges, minReadable, color, layout } = require("../tokens");
const preset = require("../tailwind-preset");

/** Evaluate a clamp(min rem, a rem + b vw, max rem) the way a browser does, at a viewport width (16 px root). */
function px(css, width) {
  if (!css.startsWith("clamp(")) return parseFloat(css) * 16;
  const [lo, mid, hi] = css.slice(6, -1).split(/,\s*/);
  const [a, b] = mid.split(" + ");
  return Math.min(parseFloat(hi) * 16, Math.max(parseFloat(lo) * 16, parseFloat(a) * 16 + (parseFloat(b) * width) / 100));
}

function classes() {
  const out = {};
  const api = { addComponents: (r) => Object.assign(out, r), addBase: () => {} };
  for (const plugin of preset.plugins) plugin(api);
  return out;
}

test("the scale: each role's range, weights, tracking", () => {
  assert.deepEqual(fontSizeRanges, {
    display: [34, 56], h1: [28, 40], h2: [22, 30], h3: [17, 21], "body-lg": [16, 19], body: [15, 17], label: [14, 16], small: [13, 15], caption: [12, 12],
  });
  assert.deepEqual(Object.fromEntries(Object.entries(typeScale).map(([r, t]) => [r, t.weight])), {
    display: "700", h1: "700", h2: "700", h3: "600", "body-lg": "400", body: "400", label: "600", small: "400", caption: "700",
  });
  assert.equal(typeScale.display.tracking, -0.8);
  assert.equal(typeScale.h1.tracking, -0.4);
  assert.equal(minReadable, 13);
  assert.equal(color.muted, "#3D4A4E");
  assert.equal(layout.page.maxWidth, 1200);
});

test("the preset's classes are fluid: min at 360 px, max at 1440 px, linear between", () => {
  const c = classes();
  for (const role of Object.keys(typeScale)) {
    const css = c[`.text-${role}`].fontSize;
    for (const w of [320, 360, 390, 768, 1024, 1093, 1280, 1440, 1920]) {
      assert.ok(Math.abs(px(css, w) - fontSizeAt(role, w)) < 0.05, `${role} at ${w}: ${px(css, w)} vs ${fontSizeAt(role, w)}`);
    }
  }
  assert.equal(c[".text-caption"].textTransform, "uppercase");
  assert.equal(c[".text-caption"].letterSpacing, "0.06em");
  assert.equal(c[".text-display"].letterSpacing, "-0.8px");
  assert.equal(c[".container-page"].maxWidth, "1296px", "1200 px of content plus the 48 px desktop gutters");
});

// R55 (the r54 review): the website from 1024 px has prices, bill lines and descriptions (text-small) at 14 px or more
// and body text at 15 px or more; the admin console has no text under 14 px at any width.
function classesOf(p) {
  const out = {};
  for (const plugin of p.plugins) plugin({ addComponents: (r) => Object.assign(out, r), addBase: () => {} });
  return out;
}
function maxPx(css, width) {
  if (!css.startsWith("max(")) return px(css, width);
  const inner = css.slice(4, -1);
  const i = inner.indexOf(", ");
  return Math.max(parseFloat(inner.slice(0, i)) * 16, px(inner.slice(i + 2), width));
}
test("website desktop: body at least 15 px, small at least 14 px at 1024, 1280 and 1440 px", () => {
  const c = classesOf(preset);
  for (const w of [1024, 1280, 1440]) {
    const small = c[".text-small"]["@media (min-width: 1024px)"].fontSize;
    assert.ok(maxPx(small, w) >= 14, `small at ${w}: ${maxPx(small, w)}`);
    assert.ok(px(c[".text-body"].fontSize, w) >= 15, `body at ${w}`);
    for (const role of ["label", "body-lg", "h3", "h2", "h1", "display"]) assert.ok(px(c[`.text-${role}`].fontSize, w) >= 14, `${role} at ${w}`);
  }
  // phones keep the scale (13 px small at 360 px)
  assert.ok(Math.abs(px(c[".text-small"].fontSize, 360) - 13) < 0.01);
});
test("admin: no role under 14 px at any width", () => {
  const c = classesOf(preset.admin);
  for (const role of Object.keys(typeScale)) {
    for (const w of [360, 768, 1024, 1280, 1440]) assert.ok(px(c[`.text-${role}`].fontSize, w) >= 14 - 1e-9, `${role} at ${w}: ${px(c[`.text-${role}`].fontSize, w)}`);
  }
});

test("R66: spacing steps and named sizes are fluid: their usual size at 360 px, fluidSpace times it at 1440 px", () => {
  const { fluidSpace, sizes } = require("../tokens");
  const sp = preset.theme.spacing;
  assert.equal(sp[0], "0px");
  assert.equal(sp.px, "1px");
  for (const n of [1, 4, 6, 10, 16, 64]) {
    assert.ok(Math.abs(px(sp[String(n)], 360) - n * 4) < 0.05, `step ${n} at 360`);
    assert.ok(Math.abs(px(sp[String(n)], 1440) - n * 4 * fluidSpace) < 0.05, `step ${n} at 1440`);
    assert.ok(px(sp[String(n)], 768) > n * 4 && px(sp[String(n)], 768) < n * 4 * fluidSpace, `step ${n} at 768 between`);
  }
  for (const [k, [lo, hi]] of Object.entries(sizes)) {
    const css = preset.theme.extend.width[k];
    assert.ok(Math.abs(px(css, 360) - lo) < 0.05 && Math.abs(px(css, 1440) - hi) < 0.05, `w-${k}`);
    assert.equal(preset.theme.extend.minHeight[k], css);
  }
  assert.ok(sizes.tap[0] >= 44, "a tap target is at least 44 px");
});
