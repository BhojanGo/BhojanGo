import assert from "node:assert/strict";
import { test } from "node:test";

import { NO_BANNER_ROUTES } from "../lib/offline-routes.ts";

test("R61: no 'Not receiving orders' banner on apply, join, sign-in and code; yes on the kitchen screens", () => {
  for (const p of ["/apply", "/join", "/sign-in", "/code"]) assert.ok(NO_BANNER_ROUTES.test(p), p);
  for (const p of ["/orders", "/menu", "/payouts", "/help", "/account", "/kitchens"]) assert.ok(!NO_BANNER_ROUTES.test(p), p);
});
