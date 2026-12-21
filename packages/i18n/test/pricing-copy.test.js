// node --test: restaurant-facing copy states the real model (0% commission), in every language.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const LANGS = ["en", "es", "hi", "te", "ta", "kn", "mr", "bn"];
const load = (l) => JSON.parse(fs.readFileSync(path.join(__dirname, "..", "messages", `${l}.json`), "utf8"));
const get = (o, k) => k.split(".").reduce((a, p) => a?.[p], o);

const OLD_KEYS = ["fact_commission_range", "fact_commission_one", "why_commission_range", "why_commission_start_city",
  "why_commission_start", "why_commission_one", "why_commission_flat", "why_commission_never", "why_commission_unknown"];
const PROMISES = ["home.kitchens_body", "partner.join.sub", "kitchen_join.lead", "kitchen_join.meta_description", "kitchen_join.why_commission_title",
  "kitchen_join.why_commission_body", "kitchen_join.faq_fees_a"];

test("no old commission tiers or 'food only' promises; every language promises 0%", () => {
  const en = load("en");
  for (const l of LANGS) {
    const m = load(l);
    for (const k of OLD_KEYS) assert.equal(m.kitchen_join[k], undefined, `${l} kitchen_join.${k} is gone`);
    for (const k of PROMISES) {
      const v = get(m, k);
      assert.ok(typeof v === "string" && v.includes("0%"), `${l} ${k} says 0%`);
      assert.ok(!/\{(max|start|percent)\}/.test(v), `${l} ${k} has no tier placeholders`);
      if (l !== "en") assert.notEqual(v, get(en, k), `${l} ${k} is translated`);
    }
    assert.ok(!/on food only/i.test(JSON.stringify(m)), `${l} has no "on food only"`);
  }
});

test("every platform fee percent in the partner copy states the minimum (a {min} amount), in every language", () => {
  for (const l of LANGS) {
    const m = load(l);
    for (const k of ["kitchen_join.why_commission_body"]) {
      const v = get(m, k);
      assert.ok(/10%/.test(v) && /5%/.test(v), `${l} ${k} states 10% and 5%`);
      assert.ok(v.includes("{min}"), `${l} ${k} states the minimum`);
    }
  }
});

test("help articles that state the platform fee percent also state the minimum (the country's own in its variant)", () => {
  const root = path.join(__dirname, "..", "..", "..", "tools", "seed", "help");
  for (const l of ["en", "es", "hi"]) {
    for (const f of fs.readdirSync(path.join(root, l))) {
      const text = fs.readFileSync(path.join(root, l, f), "utf8");
      if (/\b10%/.test(text) && /\b5%/.test(text) && /plataforma|platform|प्लेटफ़ॉर्म/i.test(text)) assert.ok(text.includes(f.includes(".US.") ? "$0.99" : f.includes(".IN.") ? "₹15" : "$0.99 / ₹15"), `${l}/${f} states the minimum`);
    }
  }
});
