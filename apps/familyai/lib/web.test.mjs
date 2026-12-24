import assert from "node:assert/strict";
import { test } from "node:test";

import { webAddress } from "./webAddress.ts";

test("only ordinary web pages open", () => {
  assert.equal(webAddress("https://visitghana.com/kakum"), "https://visitghana.com/kakum");
  for (const bad of ["javascript:alert(1)", "intent://x#Intent;end", "https://a:b@c.com/", "file:///sdcard/x", "", undefined]) assert.equal(webAddress(bad), null);
});
