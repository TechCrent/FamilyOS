import test from "node:test";
import assert from "node:assert/strict";
import { hrefOfNotice } from "../src/lib/noticeHref.ts";

const go = (type, more = {}) => hrefOfNotice({ source_object_type: type, source_object_id: "7", department: "D01", ...more });

test("a notice opens what it is about", () => {
  assert.equal(go("AssistantBriefing"), "/command-centre/ask?view=briefing&briefing=7");
  assert.equal(go("ApprovalRequest"), "/command-centre/approvals?id=7");
  assert.equal(go("Meeting", { department: "D14" }), "/command-centre/governance?section=meetings&id=7");
  assert.equal(go("Project", { department: "D09" }), "/command-centre/tasks?section=projects&project=7");
  assert.equal(go("", { source_object_id: "", department: "D10", opens: { type: "Conversation", id: "9" } }), "/command-centre/messages?id=9");
  assert.equal(go("Property", { department: "D05" }), "/command-centre/property?id=7");
  assert.equal(go("Deal", { department: "D06" }), "/command-centre/deals?id=7");
  assert.equal(go("MaintenanceRequest", { department: "D05", opens: { type: "Property", id: "9" } }), "/command-centre/property?id=9");
  assert.equal(go("Loan", { department: "D07" }), "/command-centre/finance");
});

test("one that is hidden, or about nothing with a page, leads nowhere", () => {
  assert.equal(go("Property", { department: "D05", restricted: true }), undefined);
  assert.equal(hrefOfNotice({ department: "D01" }), undefined);
});
