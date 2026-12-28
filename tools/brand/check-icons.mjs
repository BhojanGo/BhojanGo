// Pipeline check for launcher icons (R71). For every app it composites the adaptive icon
// (background + foreground) on Android's 108dp canvas, masks it as circle, squircle and rounded
// square, themed off and on (Material You: the monochrome layer tinted on a themed ground), writes
// a contact sheet, and FAILS when the logo is missing, cut, or the same colour as its ground.
//   node tools/brand/check-icons.mjs [--apps <dir>] [--out <dir>]
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const SIZE = 432; // 108dp x 4
const SAFE_R = (33 / 108) * SIZE; // 66dp safe-zone circle
const MIN_CONTRAST = 3;
const MIN_OPAQUE = 0.03; // share of the canvas the logo must cover
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const lum = ([r, g, b]) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
const lin = (v) => ((v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
export const contrast = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

async function layer(path) {
  const { data } = await sharp(path).resize(SIZE, SIZE).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  return data;
}

/** Problems with one app's adaptive icon; [] when fine. */
export async function checkApp(name, { ground, foreground, monochrome }) {
  const problems = [];
  const fg = await layer(foreground);
  let opaque = 0, cut = 0;
  const sum = [0, 0, 0];
  for (let y = 0; y < SIZE; y++) {
    for (let x = 0; x < SIZE; x++) {
      const i = (y * SIZE + x) * 4;
      if (fg[i + 3] < 128) continue;
      opaque++;
      sum[0] += fg[i]; sum[1] += fg[i + 1]; sum[2] += fg[i + 2];
      if (Math.hypot(x + 0.5 - SIZE / 2, y + 0.5 - SIZE / 2) > SAFE_R) cut++;
    }
  }
  if (opaque / (SIZE * SIZE) < MIN_OPAQUE) problems.push(`${name}: logo missing (foreground is almost empty)`);
  else {
    const mean = sum.map((v) => Math.round(v / opaque));
    const c = contrast(mean, hex(ground));
    if (c < MIN_CONTRAST) problems.push(`${name}: logo is the same colour as its background (contrast ${c.toFixed(2)}:1, need ${MIN_CONTRAST}:1)`);
  }
  if (cut > 0) problems.push(`${name}: logo is cut, ${cut} pixels lie outside the safe zone`);
  if (!monochrome) problems.push(`${name}: monochrome layer missing (themed icons)`);
  else {
    const m = await layer(monochrome);
    let mo = 0;
    for (let i = 3; i < m.length; i += 4) if (m[i] >= 128) mo++;
    if (mo / (SIZE * SIZE) < MIN_OPAQUE) problems.push(`${name}: monochrome layer is empty`);
  }
  return problems;
}

/** Pixel agreement of two monochrome layers, counted over the pixels either one fills (empty canvas does not count). */
export async function agreement(pathA, pathB) {
  const [a, b] = await Promise.all([layer(pathA), layer(pathB)]);
  let same = 0, union = 0;
  for (let i = 3; i < a.length; i += 4) {
    const [x, y] = [a[i] >= 128, b[i] >= 128];
    if (x || y) union++;
    if (x && y) same++;
  }
  return same / union;
}

/** Themed icons must tell the apps apart: no two monochrome layers may be near-identical. */
export async function checkDistinct(apps, max = 0.97) {
  const problems = [];
  for (let i = 0; i < apps.length; i++) for (let j = i + 1; j < apps.length; j++) {
    const [[na, a], [nb, b]] = [apps[i], apps[j]];
    if (!a.monochrome || !b.monochrome) continue;
    const r = await agreement(a.monochrome, b.monochrome);
    if (r > max) problems.push(`${na} and ${nb}: themed icons are ${(r * 100).toFixed(1)}% identical, add a badge so they differ at a glance`);
  }
  return problems;
}

const maskSvg = (shape) => {
  const r = { circle: SIZE / 2, squircle: SIZE * 0.36, rounded: SIZE * 0.16 }[shape];
  return Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${SIZE}" height="${SIZE}"><rect width="${SIZE}" height="${SIZE}" rx="${r}" fill="#fff"/></svg>`);
};

async function render({ ground, foreground, monochrome }, shape, themed) {
  const base = themed
    ? { bg: { r: 0xd7, g: 0xe8, b: 0xea, alpha: 1 }, art: monochrome, tint: "#0B5D66" }
    : { bg: { r: hex(ground)[0], g: hex(ground)[1], b: hex(ground)[2], alpha: 1 }, art: foreground };
  let art = sharp(base.art).resize(SIZE, SIZE);
  if (themed) art = sharp(await sharp({ create: { width: SIZE, height: SIZE, channels: 4, background: base.tint } }).composite([{ input: await art.png().toBuffer(), blend: "dest-in" }]).png().toBuffer());
  const flat = await sharp({ create: { width: SIZE, height: SIZE, channels: 4, background: base.bg } })
    .composite([{ input: await art.png().toBuffer() }]).png().toBuffer();
  return sharp(flat).composite([{ input: maskSvg(shape), blend: "dest-in" }]).png().toBuffer();
}

export async function sheet(apps, out) {
  const shapes = ["circle", "squircle", "rounded"];
  const pad = 24, label = 28, cell = SIZE / 2;
  const cols = shapes.length * 2;
  const W = pad + 90 + cols * (cell + pad), H = label * 2 + pad + apps.length * (cell + pad);
  const tiles = [];
  const texts = [];
  let y = label * 2 + pad;
  for (const [name, a] of apps) {
    texts.push(`<text x="${pad}" y="${y + cell / 2}" font-size="16" font-family="sans-serif" fill="#111">${name}</text>`);
    let x = pad + 90;
    for (const themed of [false, true]) for (const s of shapes) {
      tiles.push({ input: await sharp(await render(a, s, themed)).resize(cell, cell).png().toBuffer(), left: x, top: y });
      x += cell + pad;
    }
    y += cell + pad;
  }
  shapes.forEach((s, i) => texts.push(`<text x="${pad + 90 + i * (cell + pad)}" y="${label}" font-size="15" font-family="sans-serif" fill="#111">themed off: ${s}</text>`));
  shapes.forEach((s, i) => texts.push(`<text x="${pad + 90 + (i + 3) * (cell + pad)}" y="${label}" font-size="15" font-family="sans-serif" fill="#111">themed on: ${s}</text>`));
  const labels = Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}">${texts.join("")}</svg>`);
  mkdirSync(dirname(out), { recursive: true });
  await sharp({ create: { width: W, height: H, channels: 4, background: "#F4F6F6" } })
    .composite([...tiles, { input: labels }]).png({ compressionLevel: 9 }).toFile(out);
}

/** Reads each app's app.json android.adaptiveIcon from appsDir. */
export function loadApps(appsDir) {
  return ["customer", "partner", "rider"].map((n) => {
    const dir = join(appsDir, n);
    const ai = JSON.parse(readFileSync(join(dir, "app.json"), "utf8")).expo.android.adaptiveIcon;
    return [n, { ground: ai.backgroundColor, foreground: resolve(dir, ai.foregroundImage), monochrome: ai.monochromeImage && resolve(dir, ai.monochromeImage) }];
  });
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const arg = (k, d) => (process.argv.includes(k) ? process.argv[process.argv.indexOf(k) + 1] : d);
  const apps = loadApps(resolve(arg("--apps", join(root, "apps"))));
  const out = resolve(arg("--out", join(root, "icon-check")));
  const problems = [];
  for (const [n, a] of apps) problems.push(...(await checkApp(n, a)));
  problems.push(...(await checkDistinct(apps)));
  await sheet(apps, join(out, "icon-sheet.png"));
  console.log(`contact sheet: ${join(out, "icon-sheet.png")}`);
  if (problems.length) { console.error(problems.join("\n")); process.exit(1); }
  console.log("icons ok: logo present, uncut and readable in every mask, themed layer present");
}
