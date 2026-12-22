// node --test: R59, started offline (no Markets data, no locale) dollars still read "$42.06", not "US$42.06".
import assert from "node:assert/strict";
import test from "node:test";

import { formatMoney } from "../src/locale.ts";

test("no locale: the plain currency symbol", () => {
  assert.equal(formatMoney(42.06, "USD", undefined), "$42.06");
  assert.equal(formatMoney(42.06, "USD", "en-US"), "$42.06");
});
