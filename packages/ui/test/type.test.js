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
    display: [30, 44], h1: [26, 36], h2: [22, 28], h3: [17, 20], "body-lg": [16, 18], body: [16, 16], label: [14, 16], small: [14, 14], caption: [12, 12],
  });
  assert.deepEqual(Object.fromEntries(Object.entries(typeScale).map(([r, t]) => [r, t.weight])), {
    display: "700", h1: "700", h2: "700", h3: "600", "body-lg": "400", body: "400", label: "600", small: "400", caption: "700",
  });
  assert.equal(typeScale.display.tracking, -0.8);
  assert.equal(typeScale.h1.tracking, -0.4);
  assert.equal(minReadable, 14);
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

// R75: the website's scale: body 16, small 14, section heading 22 -> 28, page title 26 -> 36, hero headline 30 -> 44;
// headings 1.2 line height, body 1.5. The admin console has no text under 14 px at any width.
function classesOf(p) {
  const out = {};
  for (const plugin of p.plugins) plugin({ addComponents: (r) => Object.assign(out, r), addBase: () => {} });
  return out;
}
test("website scale: body 16, small 14, headings 1.2, body 1.5, hero at most 44", () => {
  const c = classesOf(preset);
  for (const w of [360, 768, 1280, 1440, 1920]) {
    assert.equal(px(c[".text-body"].fontSize, w), 16);
    assert.equal(px(c[".text-small"].fontSize, w), 14);
    assert.ok(px(c[".text-display"].fontSize, w) <= 44 + 1e-9, `hero at ${w}`);
    assert.ok(px(c[".text-h1"].fontSize, w) <= 36 + 1e-9, `page title at ${w}`);
    assert.ok(px(c[".text-h2"].fontSize, w) <= 28 + 1e-9, `section heading at ${w}`);
  }
  for (const r of ["display", "h1", "h2", "h3"]) assert.equal(c[`.text-${r}`].lineHeight, "1.2");
  for (const r of ["body", "body-lg", "small"]) assert.equal(c[`.text-${r}`].lineHeight, "1.5");
  assert.ok(Math.abs(px(c[".text-h1"].fontSize, 1440) - 36) < 0.01);
  assert.ok(Math.abs(px(c[".text-h1"].fontSize, 360) - 26) < 0.01);
});
test("one source: the apps' scale and the emails read tokens.js", () => {
  const { appTypeScale, email } = require("../tokens");
  assert.equal(appTypeScale.body.min, 15);
  assert.equal(email.size.body, 16);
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

test("admin: compact headings, page title at most 24 px and section heading at most 20 px at any width", () => {
  const c = classesOf(preset.admin);
  for (const w of [360, 768, 1280, 1440, 1920]) {
    assert.ok(px(c[".text-h1"].fontSize, w) <= 24 + 1e-9, `page title at ${w}`);
    assert.ok(px(c[".text-h2"].fontSize, w) <= 20 + 1e-9, `section heading at ${w}`);
    assert.equal(px(c[".text-body"].fontSize, w), 16);
  }
});
