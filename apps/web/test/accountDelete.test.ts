// node --test: the account deletion page's refusal messages (R69b, lib/accountDelete.ts).
import assert from "node:assert/strict";
import test from "node:test";

import { deleteProblemKey } from "../src/lib/accountDelete.ts";

test("delete account: the server's refusals in the person's words", () => {
  assert.deepEqual(deleteProblemKey({ status: 409, body: { detail: { code: "MONEY_OWED", amount: "$12.50" } } }),
    { key: "account.delete.money_owed", amount: "$12.50" });
  assert.deepEqual(deleteProblemKey({ status: 409, body: { detail: { code: "ORDERS_IN_PROGRESS" } } }), { key: "account.delete.orders_in_progress" });
  assert.deepEqual(deleteProblemKey({ status: 500 }), { key: "account.privacy.failed" });
  assert.deepEqual(deleteProblemKey(new Error("offline")), { key: "account.privacy.failed" });
  assert.deepEqual(deleteProblemKey(null), { key: "account.privacy.failed" });
});
