// node --test: whole rupees on the menu list, paise only when the owner set them.
import assert from "node:assert/strict";
import test from "node:test";

import { menuPrice } from "../lib/menuPrice.ts";

const whole = (n: number) => `W${n}`;
const cents = (n: number) => `C${n.toFixed(2)}`;

test("INR with no paise reads whole", () => {
  assert.equal(menuPrice("110.00", "INR", whole, cents), "W110");
  assert.equal(menuPrice(140, "INR", whole, cents), "W140");
});

test("INR with paise keeps them; other currencies keep cents", () => {
  assert.equal(menuPrice("110.50", "INR", whole, cents), "C110.50");
  assert.equal(menuPrice("12.00", "USD", whole, cents), "C12.00");
  assert.equal(menuPrice(null, "INR", whole, cents), "W0");
});
