// R61: layout rules the pipeline kept finding by hand, now a failing test (runs with mobile-core's tests in CI):
//  1. every screen is inside the shared <Screen> (system bars), never the native SafeAreaView;
//  2. no fixed height on a box that holds text (minHeight grows with the text-size setting; height cuts the text);
//  3. no numeric lineHeight (the type scale owns line heights as ratios of the scaled size).
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const ROOT = join(fileURLToPath(new URL(".", import.meta.url)), "..", "..", "..");
const APPS = ["customer", "rider", "partner"];

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    if (name === "node_modules" || name === "test" || name === ".expo") continue;
    const p = join(dir, name);
    if (statSync(p).isDirectory()) walk(p, out);
    else if (/\.tsx$/.test(name)) out.push(p);
  }
  return out;
}
const sources = (...dirs: string[]) => dirs.flatMap((d) => { try { return walk(d); } catch { return []; } });
const appFiles = APPS.flatMap((a) => sources(join(ROOT, "apps", a, "app"), join(ROOT, "apps", a, "lib"), join(ROOT, "apps", a, "components")));
const rel = (f: string) => relative(ROOT, f).replace(/\\/g, "/");

test("R61: no app screen uses the native SafeAreaView", () => {
  const bad = appFiles.filter((f) => /\bSafeAreaView\b/.test(readFileSync(f, "utf8")));
  assert.deepEqual(bad.map(rel), []);
});

test("R61: every route file renders inside <Screen> (or is a full-bleed screen that pads the insets itself)", () => {
  const routes = APPS.flatMap((a) => sources(join(ROOT, "apps", a, "app"))).filter((f) => !/[\\/](_layout|\+native-intent|index|gallery)\.tsx$/.test(f));
  const bad = routes.filter((f) => {
    const s = readFileSync(f, "utf8");
    return !/<Screen\b/.test(s) && !/<Split\b/.test(s) && !/useSafeAreaInsets|useStickyBar/.test(s);
  });
  assert.deepEqual(bad.map(rel), []);
});

test("R61: no fixed height on a text container (use minHeight); a fixed box says why with // fixed-ok", () => {
  const bad: string[] = [];
  for (const f of [...appFiles, ...sources(join(ROOT, "packages/mobile-core/src"))]) {
    const lines = readFileSync(f, "utf8").split("\n");
    lines.forEach((line, i) => {
      if (/fixed-ok/.test(line) || /fixed-ok/.test(lines[i - 1] ?? "") || /shadowOffset|viewBox|<Svg|<Circle|<Rect|<Path/.test(line)) return;
      const m = /(?<![\w])height: *(\d+)/.exec(line);
      if (m && Number(m[1]) >= 20 && !/(?<![\w])(min|max)?[wW]idth: *\d/.test(line)) bad.push(`${rel(f)}:${i + 1}: ${line.trim().slice(0, 90)}`);
      // R61: a named size is a fixed height too (the partner tablet's order tabs, height: KITCHEN_BUTTON, cut "Ready for pickup")
      else if (/(?<![\w])height: *[A-Z][A-Z0-9_]{2,}\b/.test(line)) bad.push(`${rel(f)}:${i + 1}: ${line.trim().slice(0, 90)}`);
    });
  }
  assert.deepEqual(bad, []);
});

test("R61: no <Text> with a fixed height", () => {
  const bad = appFiles.filter((f) => /<Text\b[^>]*style=\{[^}]*(?<![\w])height: *\d/.test(readFileSync(f, "utf8")));
  assert.deepEqual(bad.map(rel), []);
});

test("R61: no hard-coded lineHeight in the apps", () => {
  const bad = appFiles.filter((f) => /lineHeight: *[\d.]+/.test(readFileSync(f, "utf8")));
  assert.deepEqual(bad.map(rel), []);
});
