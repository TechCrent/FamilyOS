import assert from "node:assert/strict";
import { placeOfNotice } from "./noticePlace.ts";

const go = (type, more = {}) => placeOfNotice({ source_object_type: type, source_object_id: "7", department: "D01", ...more });

assert.equal(go("AssistantBriefing"), "/assistant-briefing?id=7", "a briefing opens the briefing");
assert.equal(go("AssistantReminder"), "/assistant-proactive?reminder=7");
assert.equal(go("FamilyDebt", { department: "D07" }), "/family-debt?id=7", "a family debt opens that debt");
assert.equal(go("PersonDebt", { department: "D07" }), "/debt/7", "a debt between two people opens that debt");
assert.equal(go("ApprovalRequest"), "/approval/7");
assert.equal(go("Household", { department: "D17", look: "office" }), "/household/7", "a family office change opens what changed");
assert.equal(placeOfNotice({ restricted: true, department: "D17", look: "office" }), null, "hidden from them: nowhere");
assert.equal(placeOfNotice({ department: "D01", source_object_type: "", source_object_id: "" }), null, "never Approvals by default");
assert.equal(go("UserAccount", { department: "D13", look: "two_step" }), "/two-step");
assert.equal(go("UserAccount", { department: "D13" }), "/me");
assert.equal(go("MaintenanceRequest", { department: "D05", opens: { type: "Property", id: "9" } }), "/property/9");
assert.equal(go("MaintenanceRequest", { department: "D05" }), "/property/job/7", "a contractor opens their job, not the property");
assert.equal(go("Loan", { department: "D07", opens: { type: "FinancialEntity", id: "9" } }), "/book/9");
assert.equal(go("ContributionDue", { department: "D07" }), "/finance", "a fund they can't open: their own money");
assert.equal(go("Incident", { department: "D15" }), "/incident/7");
assert.equal(go("AssistantJob", { metadata: { conversation: "c1" } }), "/assistant?id=c1");
assert.equal(go("CircleRequest", { department: "D10" }), "/circle", "a Circle request opens the Circle page");
assert.equal(go("Subscription", { department: "D18" }), "/services");
assert.equal(go("DirectoryRequest", { department: "D18" }), "/services");
assert.equal(go("SocialRelationship", { department: "D03" }), "/relationship/7");
assert.equal(go("Meeting", { department: "D14" }), "/meeting/7", "a meeting notice opens the meeting");
assert.equal(go("Election", { department: "D14" }), "/election/7");
assert.equal(go("Office", { department: "D14" }), "/governance?part=offices", "an office has no page of its own: the offices");
console.log("notice places ok");
