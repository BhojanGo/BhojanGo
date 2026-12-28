// node --test tools/brand/check-icons.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";
import { checkApp, checkDistinct, loadApps } from "./check-icons.mjs";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const tmp = join(root, "node_modules", ".cache");

test("shipped icons pass", async () => {
  for (const [n, a] of loadApps(join(root, "apps"))) assert.deepEqual(await checkApp(n, a), []);
});

test("teal logo on a teal ground fails (the old Restaurant icon)", async () => {
  const [, partner] = loadApps(join(root, "apps")).find(([n]) => n === "partner");
  const problems = await checkApp("partner", { ...partner, foreground: join(root, "apps/customer/assets/adaptive-icon.png"), ground: "#FFFFFF" });
  assert.ok(problems.some((p) => /same colour/.test(p)), problems.join());
  const tealOnTeal = await checkApp("x", { ...partner, ground: "#0B5D66", foreground: join(root, "docs/design/../../apps/partner/assets/adaptive-icon.png") });
  // partner foreground is teal; on a teal ground it must fail
  assert.ok(tealOnTeal.some((p) => /same colour/.test(p)), tealOnTeal.join());
});

test("empty foreground, oversized (cut) logo and missing monochrome fail", async () => {
  const [, a] = loadApps(join(root, "apps"))[0];
  const empty = join(tmp, "empty.png");
  await sharp({ create: { width: 1024, height: 1024, channels: 4, background: { r: 0, g: 0, b: 0, alpha: 0 } } }).png().toFile(empty).catch(async () => {
    (await import("node:fs")).mkdirSync(tmp, { recursive: true });
    await sharp({ create: { width: 1024, height: 1024, channels: 4, background: { r: 0, g: 0, b: 0, alpha: 0 } } }).png().toFile(empty);
  });
  assert.ok((await checkApp("e", { ...a, foreground: empty })).some((p) => /missing/.test(p)));
  const big = join(tmp, "big.png");
  await sharp({ create: { width: 1024, height: 1024, channels: 4, background: "#fff" } }).png().toFile(big);
  assert.ok((await checkApp("b", { ...a, foreground: big })).some((p) => /cut/.test(p)));
  assert.ok((await checkApp("m", { ...a, monochrome: undefined })).some((p) => /monochrome/.test(p)));
});

test("themed icons that look alike fail; the shipped ones differ", async () => {
  const apps = loadApps(join(root, "apps"));
  assert.deepEqual(await checkDistinct(apps), []);
  const same = [["a", apps[0][1]], ["b", { ...apps[0][1] }]];
  assert.ok((await checkDistinct(same)).some((p) => /identical/.test(p)));
});
