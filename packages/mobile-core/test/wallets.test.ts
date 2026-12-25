import assert from "node:assert/strict";
import test from "node:test";

import { methodsForPlatform } from "../src/wallets.ts";

test("an iPhone shows Apple Pay, never Google Pay; Android the other way round", () => {
  const us = ["card", "apple_pay", "google_pay"];
  assert.deepEqual(methodsForPlatform(us, "ios"), ["card", "apple_pay"]);
  assert.deepEqual(methodsForPlatform(us, "android"), ["card", "google_pay"]);
  assert.deepEqual(methodsForPlatform(["upi", "card", "net_banking"], "ios"), ["upi", "card", "net_banking"]);
});
