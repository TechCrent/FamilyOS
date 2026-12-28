import assert from "node:assert/strict";
import { answerWords, ballotCandidates, holdersLine, meetingTargets, moveItem, myNomination, whenIso, readable, sortElections, splitMeetings, stageWords, winnersOf } from "./governance.ts";

const now = Date.parse("2026-12-26T12:00:00Z");
const m = (id, at, status = "scheduled") => ({ id, starts_at: at, status });
const { coming, past } = splitMeetings([m("late", "2027-02-01T10:00:00Z"), m("soon", "2027-01-05T10:00:00Z"), m("old", "2026-11-01T10:00:00Z"), m("older", "2026-10-01T10:00:00Z"), m("off", "2027-03-01T10:00:00Z", "cancelled")], now);
assert.deepEqual(coming.map((x) => x.id), ["soon", "late"], "next meeting first");
assert.deepEqual(past.map((x) => x.id), ["off", "old", "older"].sort((a, b) => Date.parse({ off: "2027-03-01", old: "2026-11-01", older: "2026-10-01" }[b]) - Date.parse({ off: "2027-03-01", old: "2026-11-01", older: "2026-10-01" }[a])), "latest first; a cancelled one is not coming");

assert.equal(answerWords("coming"), "You're coming");
assert.equal(answerWords("present"), "You were there");
assert.equal(answerWords("remote"), "You were there");
assert.equal(answerWords("apologies"), "You can't come");
assert.equal(answerWords(null), "");

const e = (status, extra = {}) => ({ id: status, status, candidates: [], result: {}, ...extra });
assert.deepEqual(sortElections([e("certified"), e("nominations"), e("voting")]).map((x) => x.status), ["voting", "nominations", "certified"]);
assert.equal(stageWords("closed"), "Counting");

const me = { id: "c1", is_me: true, accepted: null };
assert.equal(myNomination(e("nominations", { candidates: [me, { id: "c2", is_me: false }] })), me);
assert.equal(myNomination(e("voting", { candidates: [me] })), null, "answering ends when nominations close");
assert.deepEqual(ballotCandidates(e("voting", { candidates: [{ id: "a", accepted: true }, { id: "b", accepted: false }, { id: "c", accepted: null }] })).map((c) => c.id), ["a", "c"]);
assert.deepEqual(winnersOf(e("certified", { result: { winners: ["Esi"] } })), ["Esi"]);
assert.deepEqual(winnersOf(e("certified", { result: { winners: ["Esi"], tie: true } })), [], "a tie names nobody");
assert.deepEqual(winnersOf(e("voting", { result: { winners: ["Esi"] } })), []);

assert.equal(holdersLine({ holders: [{ name: "Kofi", current: true }, { name: "Yaw", current: false }] }), "Kofi");
assert.equal(holdersLine({ holders: [] }), "Nobody holds it now");
assert.equal(readable([{ current_version: { text: " " } }, { current_version: null }, { current_version: { text: "Be kind." } }]).length, 1);
console.log("governance ok");

assert.deepEqual(meetingTargets({ can_call_meeting: true, can_call_family_meeting: true, bodies: [{ id: "b1", name: "Council" }] }).map((x) => x.id), ["family", "b1"]);
assert.deepEqual(meetingTargets({ can_call_meeting: true, can_call_family_meeting: false, bodies: [{ id: "b1", name: "Council" }] }).map((x) => x.id), ["b1"]);
assert.deepEqual(moveItem(["a", "b", "c"], 2, 0), ["c", "a", "b"]);
assert.deepEqual(moveItem(["a", "b"], 0, 5), ["a", "b"]);
assert.equal(whenIso("2027-01-05", "10:30"), new Date("2027-01-05T10:30:00").toISOString());
assert.equal(whenIso("", "10:30"), "");
assert.equal(whenIso("2027-01-05", "1:3"), "");
