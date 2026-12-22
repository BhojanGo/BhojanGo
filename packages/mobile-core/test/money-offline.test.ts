// node --test: R59, started offline (no Markets data yet) dollars still read "$42.06", not "US$42.06".
import assert from "node:assert/strict";
import test from "node:test";

import { formatMoney, localeForCurrency } from "../src/locale.ts";

test("no country and no directory: USD and INR use their own locale", () => {
  assert.equal(localeForCurrency("USD", null, []), "en-US");
  assert.equal(formatMoney(42.06, "USD", localeForCurrency("USD", null, [])), "$42.06");
  assert.equal(localeForCurrency("INR", null, []), "en-IN");
  assert.equal(localeForCurrency("EUR", null, []), undefined);
});
