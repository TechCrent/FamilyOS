import assert from "node:assert/strict";
import { pathOf } from "./linkPath.ts";

assert.equal(pathOf("familyai://settings/usage"), "/settings/usage");
assert.equal(pathOf("familyai:///?chat=42"), "/?chat=42");
assert.equal(pathOf("familyai://"), "/");
assert.equal(pathOf("https://example.com/settings"), null);
console.log("linkPath ok");
