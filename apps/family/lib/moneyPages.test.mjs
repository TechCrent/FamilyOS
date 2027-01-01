import assert from "node:assert/strict";
import { sectionOf } from "./moneyPages.ts";

for (const p of ["/finance", "/finance?ask=1", "/(tabs)/finance", "/book/1", "/deals", "/deal/2", "/debts", "/debt/3", "/family-debt", "/investment/4", "/investment/new", "/business/5", "/property/6", "/stay/7"])
  assert.equal(sectionOf(p), "money", p);
for (const p of ["/home", "/", "/tasks", "/me", "/unlock", "/messages", "/search", "/welfare?page=medicine"]) assert.notEqual(sectionOf(p), "money", p);
assert.notEqual(sectionOf("/me"), sectionOf("/home"), "each other page is on its own");
