import assert from "node:assert/strict";
import { chatHref, conversationOf, pageOf, showPush, TOLD_FOR_MS } from "./pushLogic.ts";

assert.equal(conversationOf({ conversation: "abc-123" }), "abc-123");
assert.equal(conversationOf({ conversation: "../x" }), null);
assert.equal(conversationOf({ conversation: 5 }), null);
assert.equal(conversationOf(null), null);
assert.equal(chatHref("abc-123"), "/?chat=abc-123");
assert.equal(chatHref(null), "/");
assert.equal(pageOf({ briefing: "abc-1" }), "/briefing?id=abc-1");
assert.equal(pageOf({ briefing: "../x" }), null);
assert.equal(pageOf({ reminder: "r1" }), "/proactive");
assert.equal(pageOf(null), null);

const told = new Map([["abc", 1000]]);
assert.equal(showPush({ conversation: "abc" }, told, 1000 + 5000), false, "already told by this phone's own notice");
assert.equal(showPush({ conversation: "abc" }, told, 1000 + TOLD_FOR_MS + 1), true, "an old notice doesn't hide a new one");
assert.equal(showPush({ conversation: "other" }, told, 2000), true);
assert.equal(showPush({}, told, 2000), true, "no chat: always shown");
console.log("pushLogic ok");
