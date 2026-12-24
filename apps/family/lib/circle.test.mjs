import assert from "node:assert/strict";
import { inviteStatus } from "./circle.ts";

const invite = (over) => ({ id: "1", kind: "invite", status: "waiting", name: "Kofi", created_at: "", decided_at: null, expired: false, opened: false, ...over });

assert.equal(inviteStatus(invite({})), "Not scanned yet");
assert.equal(inviteStatus(invite({ opened: true })), "Waiting for approval");
assert.equal(inviteStatus(invite({ expired: true, opened: true })), "Expired");
assert.equal(inviteStatus(invite({ status: "approved", expired: true })), "Approved");
assert.equal(inviteStatus(invite({ status: "refused" })), "Refused");
assert.equal(inviteStatus(invite({ status: "withdrawn" })), "Withdrawn");
console.log("circle ok");
