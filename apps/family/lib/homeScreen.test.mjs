import test from "node:test";
import assert from "node:assert/strict";
import { ADDED, ASK_AGAIN_DAYS, askedLately, mayAsk, phoneFrom } from "./homeScreen.ts";

const NOW = Date.UTC(2026, 11, 26);
const DAY = 86_400_000;
const iphone = { phone: "iphone", added: false, kept: null, now: NOW, browserOffers: false, busy: false };

test("knows an iPhone, an iPad that says it's a Mac, an Android phone and a computer", () => {
  assert.equal(phoneFrom("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) Safari/604.1", 5), "iphone");
  assert.equal(phoneFrom("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605.1.15", 5), "iphone");
  assert.equal(phoneFrom("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605.1.15", 0), null);
  assert.equal(phoneFrom("Mozilla/5.0 (Linux; Android 16; Pixel 8) Chrome/143.0", 5), "android");
  assert.equal(phoneFrom("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/143.0", 10), null);
});

test("asks on an iPhone, and on Android only when the browser can add it", () => {
  assert.equal(mayAsk(iphone), true);
  assert.equal(mayAsk({ ...iphone, phone: "android" }), false);
  assert.equal(mayAsk({ ...iphone, phone: "android", browserOffers: true }), true);
  assert.equal(mayAsk({ ...iphone, phone: null, browserOffers: true }), false);
});

test("never from the home screen itself, or in the middle of something", () => {
  assert.equal(mayAsk({ ...iphone, added: true }), false);
  assert.equal(mayAsk({ ...iphone, busy: true }), false);
});

test("not now lasts two weeks; added lasts for good", () => {
  assert.equal(askedLately(String(NOW - DAY), NOW), true);
  assert.equal(askedLately(String(NOW - (ASK_AGAIN_DAYS + 1) * DAY), NOW), false);
  assert.equal(askedLately(ADDED, NOW), true);
  assert.equal(askedLately("rubbish", NOW), false);
  assert.equal(askedLately(null, NOW), false);
});
