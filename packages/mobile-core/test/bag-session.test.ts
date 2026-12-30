// node --test: R73 (v4 on a real phone): an India bag with a ₹20 tip, signed out, then a Boise account signed in and a
// Boise dish added: the "new" bag still had the tip, now $20.00. A new restaurant's bag starts with no tip, and
// signing out empties the bag.
import assert from "node:assert/strict";
import test from "node:test";

import { bagFollowsSession, useBag } from "../src/bag.ts";

const dish = (id: string, unitPrice: number) => ({ menuItemId: id, name: id, unitPrice, quantity: 1, picks: [], summary: "" });

test("a bag from another restaurant starts with no tip; the same restaurant keeps it", () => {
  useBag.getState().clear();
  useBag.getState().add({ id: "banjara", name: "Banjara Dosa Co." }, dish("dosa", 110));
  useBag.getState().setTip(20);
  useBag.getState().add({ id: "banjara", name: "Banjara Dosa Co." }, dish("podi", 140));
  assert.equal(useBag.getState().tip, 20);
  useBag.getState().add({ id: "boise-bowl", name: "Boise Bowl Co." }, dish("bowl", 14.5));
  assert.deepEqual([useBag.getState().restaurantId, useBag.getState().lines.length, useBag.getState().tip], ["boise-bowl", 1, 0]);
});

test("signing out empties the bag; a sign-in keeps a bag filled while signed out", () => {
  let listener: ((s: { status: string }, prev: { status: string }) => void) | null = null;
  bagFollowsSession({ subscribe: (l) => { listener = l; } });
  useBag.getState().clear();
  useBag.getState().add({ id: "banjara", name: "Banjara Dosa Co." }, dish("dosa", 110));
  useBag.getState().setTip(20);
  listener!({ status: "signed-in" }, { status: "signed-out" });
  assert.equal(useBag.getState().lines.length, 1);
  listener!({ status: "signed-in" }, { status: "signed-in" });
  assert.equal(useBag.getState().lines.length, 1);
  listener!({ status: "signed-out" }, { status: "signed-in" });
  assert.deepEqual([useBag.getState().restaurantId, useBag.getState().lines.length, useBag.getState().tip], [null, 0, 0]);
});

// R80 (v7 from Play): with the delivery point cleared, an India bag read "$399.00" and asked the US for payments. The bag
// keeps the restaurant's currency and country; a line from a screen that doesn't know them keeps the same kitchen's.
test("the bag keeps the restaurant's currency and country", () => {
  useBag.getState().clear();
  useBag.getState().add({ id: "forno", name: "Forno Fiamma", currency: "INR", country: "IN" }, dish("margherita", 399));
  useBag.getState().add({ id: "forno", name: "Forno Fiamma" }, dish("garlic-bread", 149));
  assert.deepEqual([useBag.getState().currency, useBag.getState().country], ["INR", "IN"]);
  useBag.getState().add({ id: "boise-bowl", name: "Boise Bowl Co." }, dish("bowl", 14.5));
  assert.deepEqual([useBag.getState().currency, useBag.getState().country], [null, null]);
  useBag.getState().add({ id: "boise-bowl", name: "Boise Bowl Co.", currency: "USD", country: "US" }, dish("salad", 9));
  assert.deepEqual([useBag.getState().currency, useBag.getState().country], ["USD", "US"]);
  useBag.getState().setQuantity(useBag.getState().lines[0]!.key, 0);
  useBag.getState().setQuantity(useBag.getState().lines[0]!.key, 0);
  assert.deepEqual([useBag.getState().restaurantId, useBag.getState().currency], [null, null]);
});
