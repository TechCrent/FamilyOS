import assert from "node:assert/strict";
import { browserOffer } from "./browserNoticesLogic.ts";

const off = { key: "k", on: false, canNotify: true, iPhone: false };
assert.equal(browserOffer(off), "turn-on");
assert.equal(browserOffer({ ...off, on: true }), null);
assert.equal(browserOffer({ ...off, key: "" }), null, "the server has no key yet");
assert.equal(browserOffer({ ...off, canNotify: false }), null, "a browser that can't");
assert.equal(browserOffer({ ...off, canNotify: false, iPhone: true }), "steps");
assert.equal(browserOffer({ ...off, iPhone: true }), "turn-on", "an iPhone opened from the home screen");
console.log("browserNotices ok");
