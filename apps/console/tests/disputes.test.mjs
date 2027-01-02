import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { hrefOfNotice } from "../src/lib/noticeHref.ts";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8").replace(/\r\n/g, "\n");
assert.equal(read("../src/lib/disputes.ts"), read("../../family/lib/disputes.ts"), "the console and the family app say the same");
assert.equal(hrefOfNotice({ department: "D07", source_object_type: "DecisionDispute", source_object_id: "1" }), "/command-centre/activity?tab=disputes");
assert.equal(hrefOfNotice({ department: "D01", source_object_type: "AdminEditDispute", source_object_id: "1" }), "/command-centre/activity?tab=disputes");
