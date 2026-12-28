// Every app icon, adaptive icon, splash image, notification icon and favicon,
// generated from the logo SVGs in docs/design/logo (P16).
//   pnpm brand:assets
// Re-run after changing a logo; commit the PNGs it writes.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const logo = (name) => readFileSync(join(root, "docs/design/logo", name), "utf8");
const MARK = { teal: logo("mark-teal.svg"), white: logo("mark-white.svg") };

/** The mark drawn in one colour (Android notification icons must be white on transparent). */
const silhouette = MARK.white.replace(/#E8A93C/g, "#FFFFFF");

async function png(svg, size, out, { scale = 1, background = { r: 0, g: 0, b: 0, alpha: 0 } } = {}) {
  mkdirSync(dirname(out), { recursive: true });
  const inner = Math.round(size * scale);
  const art = await sharp(Buffer.from(svg), { density: 600 }).resize(inner, inner).png().toBuffer();
  await sharp({ create: { width: size, height: size, channels: 4, background } })
    .composite([{ input: art, gravity: "center" }])
    .png()
    .toFile(out);
  return out;
}

/** A .ico holding PNG images (16, 32, 48): browsers and Windows read PNG-in-ICO. */
async function ico(svg, out) {
  const sizes = [16, 32, 48];
  const images = await Promise.all(sizes.map((s) => sharp(Buffer.from(svg), { density: 600 }).resize(s, s).png().toBuffer()));
  const header = Buffer.alloc(6 + 16 * sizes.length);
  header.writeUInt16LE(0, 0);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(sizes.length, 4);
  let offset = header.length;
  sizes.forEach((s, i) => {
    const e = 6 + 16 * i;
    header.writeUInt8(s, e);
    header.writeUInt8(s, e + 1);
    header.writeUInt16LE(1, e + 4);
    header.writeUInt16LE(32, e + 6);
    header.writeUInt32LE(images[i].length, e + 8);
    header.writeUInt32LE(offset, e + 12);
    offset += images[i].length;
  });
  writeFileSync(out, Buffer.concat([header, ...images]));
  return out;
}

const hex = (h) => ({ r: parseInt(h.slice(1, 3), 16), g: parseInt(h.slice(3, 5), 16), b: parseInt(h.slice(5, 7), 16), alpha: 1 });

// The three apps, each distinct at a glance but the same "b" mark with steam:
//   customer = white mark on teal, Restaurant = teal mark on white, Delivery = dark mark on saffron.
// Adaptive icon (Android 108dp canvas): the mark is centred on its own bounding box and sized so
// its farthest corner sits inside the 66dp safe circle, so no launcher mask can cut it.
// Teal mark on a teal ground (the old Restaurant icon) is the failure tools/brand/check-icons.mjs catches.
const TEAL = "#0B5D66";
const recolor = (svg, from, to) => svg.replace(new RegExp(from, "gi"), to);
const crop = (svg) => svg.replace('viewBox="0 0 40 40"', 'viewBox="-1.25 -2 40 40"').replace(/<rect[^>]*\/>/, "");
const APPS = {
  customer: { icon: "icon-customer.svg", ground: TEAL, foreground: MARK.white, splash: MARK.teal },
  rider: { icon: "icon-rider.svg", ground: "#E8A93C", foreground: logo("icon-rider.svg"), splash: MARK.white, badge: { fill: "#111418", glyph: "pin" } },
  partner: { icon: "icon-partner.svg", ground: "#FFFFFF", foreground: recolor(logo("icon-partner.svg"), "<path d=\"M7 38.5h27\"[^>]*/>", ""), splash: MARK.teal, badge: { fill: "#D4932A", glyph: "fork" } },
};

// Restaurant and Delivery carry a small badge at the lower right, in the normal and the themed
// layer (so themed icons differ too). The mark shrinks and moves up-left; the badge stays inside
// the 66dp safe circle (radius 312 of 1024).
const MARK_COLORS = "(#E8A93C|#D4932A|#111418|#FFFFFF|#0B5D66)";
const GLYPH = {
  pin: (fg, hole) => `<path d="M12 2C8.1 2 5 5.1 5 9c0 5.2 7 13 7 13s7-7.8 7-13c0-3.9-3.1-7-7-7z" fill="${fg}"/><circle cx="12" cy="9" r="2.6" fill="${hole}"/>`,
  fork: (fg) => `<path d="M6 3v5a2 2 0 0 0 4 0V3M8 3v18M17 21V3c-2.2 1-3.5 4-3.5 8H17" fill="none" stroke="${fg}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`,
};
const inner = (svg) => svg.replace(/^[\s\S]*?<svg[^>]*>/, "").replace(/<\/svg>\s*$/, "").replace(/<rect[^>]*\/>/, "");
function adaptiveSvg(a, mono) {
  if (!a.badge) {
    const m = crop(a.foreground);
    return mono ? recolor(m, MARK_COLORS, "#000000") : m;
  }
  let art = inner(a.foreground);
  if (mono) art = recolor(art, MARK_COLORS, "#000000");
  const [bx, by, br] = [512 + 140, 512 + 140, 95];
  const g = (br * 1.3) / 24;
  const place = (body) => `<g transform="translate(${bx - 12 * g} ${by - 12 * g}) scale(${g})">${body}</g>`;
  const badge = mono
    ? `<mask id="cut" maskUnits="userSpaceOnUse" x="0" y="0" width="1024" height="1024"><rect width="1024" height="1024" fill="#fff"/>${place(GLYPH[a.badge.glyph]("#000", "#fff"))}</mask><circle cx="${bx}" cy="${by}" r="${br}" fill="#000" mask="url(#cut)"/>`
    : `<circle cx="${bx}" cy="${by}" r="${br}" fill="${a.badge.fill}"/>${place(GLYPH[a.badge.glyph]("#fff", a.badge.fill))}`;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024"><g transform="translate(447 457) scale(10.5) translate(-18.75 -18)">${art}</g>${badge}</svg>`;
}
const written = [];
for (const [app, a] of Object.entries(APPS)) {
  const dir = join(root, "apps", app, "assets");
  written.push(await png(logo(a.icon), 1024, join(dir, "icon.png")));
  written.push(await png(adaptiveSvg(a, false), 1024, join(dir, "adaptive-icon.png"), { scale: a.badge ? 1 : 0.625 }));
  // Themed icons (Android 13): one solid shape, the system tints it. Steam included.
  const mono = adaptiveSvg(a, true);
  written.push(await png(mono, 1024, join(dir, "adaptive-icon-monochrome.png"), { scale: a.badge ? 1 : 0.625 }));
  written.push(await png(a.splash, 512, join(dir, "splash-icon.png")));
  written.push(await png(silhouette, 96, join(dir, "notification-icon.png"), { scale: 0.9 }));
  written.push(await png(logo(a.icon), 48, join(dir, "favicon.png")));
  // Google Play store icon: 512 x 512 full-bleed, no transparency.
  const play = join(dir, "play-icon-512.png");
  await sharp(Buffer.from(logo(a.icon)), { density: 600 }).resize(512, 512).flatten({ background: a.ground }).png({ compressionLevel: 9 }).toFile(play);
  written.push(play);
}

// Web and admin (Next.js app-directory icon files).
for (const [app, svg, bg] of [["web", logo("icon-customer.svg"), null], ["admin", MARK.teal, "#F4F6F6"]]) {
  const dir = join(root, "apps", app, "src", "app");
  const opts = bg ? { background: hex(bg), scale: 0.78 } : {};
  written.push(await png(svg, 512, join(dir, "icon.png"), opts));
  written.push(await png(svg, 180, join(dir, "apple-icon.png"), opts));
  written.push(await ico(svg, join(dir, "favicon.ico")));
}

console.log(written.map((p) => p.slice(root.length + 1)).join("\n"));
