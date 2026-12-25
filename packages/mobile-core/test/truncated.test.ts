import assert from "node:assert/strict";
import test from "node:test";

import { wasTruncated } from "../src/ui/truncated.ts";

test("a label cut to fewer characters than it has is truncated", () => {
  assert.equal(wasTruncated([{ text: "ORDE" }], 1, "ORDERS"), true);
  assert.equal(wasTruncated([{ text: "Payouts" }], 1, "Payouts"), false);
  assert.equal(wasTruncated([{ text: "Not taking " }, { text: "orders" }], 2, "Not taking orders right now"), true);
  assert.equal(wasTruncated([{ text: "Short" }], 2, "Short"), false, "fewer lines than allowed: never cut");
  assert.equal(wasTruncated([{ text: "a" }], 1, null), false, "nested children: not judged");
});
