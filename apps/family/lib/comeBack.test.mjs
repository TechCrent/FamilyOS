import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { forgetPlace, keepPlace, leaving, placeFrom, readWritten, settled, takePlace, visit } from "./comeBack.ts";

assert.equal(placeFrom("/task/7", ["task", "[id]"], { id: "7" }), "/task/7");
assert.equal(placeFrom("/family", ["family"], { page: "review" }), "/family?page=review");
assert.equal(placeFrom("/conversation/9", ["conversation", "[id]"], { id: "9", draft: "a & b" }), "/conversation/9?draft=a%20%26%20b");
for (const path of ["/", "/unlock", "/home", "/my-details", "/two-step", "/compose/photos", "/viewer", "/join"]) assert.equal(placeFrom(path, [], {}), null, path);

keepPlace("/tasks", 1000);
keepPlace(null, 1000);
assert.equal(takePlace(2000), "/tasks", "nothing worth keeping leaves the last place alone");
assert.equal(takePlace(2000), null, "used once");
keepPlace("/tasks", 0);
assert.equal(takePlace(16 * 60 * 1000), null, "too long ago");
keepPlace("/tasks");
forgetPlace();
assert.equal(takePlace(), null, "forgotten on sign-out");

const MIN = 60 * 1000;
assert.equal(leaving(), null, "nowhere yet: Home");
assert.equal(visit("/task/7", "/task/7"), "/task/7");
assert.equal(leaving(), "/task/7");
assert.equal(visit("/compose/photos", null), "/task/7", "under the photo picker is the page it opened from");
assert.equal(visit("/unlock", null), null);
assert.equal(leaving(), "/task/7", "the lock screen doesn't lose the page");
visit("/home", null);
assert.equal(leaving(), null, "on Home there is nothing to come back to");
visit("/conversation/9", "/conversation/9?draft=my%20words&focus=4&title=Ama");
assert.equal(leaving(), "/conversation/9?focus=4", "no words are written to the phone");
forgetPlace();
assert.equal(leaving(), null, "forgotten on sign-out");
keepPlace("/book/3", 0);
assert.equal(leaving(MIN), "/book/3", "left again before the app finished opening");
assert.equal(leaving(16 * MIN), null);
settled();
assert.equal(takePlace(MIN), null, "a link opened instead: the old place is dropped");

const written = (over = {}) => JSON.stringify({ user: "ama", place: "/task/7", at: 0, ...over });
assert.equal(readWritten(written(), "ama", 14 * MIN), "/task/7");
assert.equal(readWritten(written(), "ama", 15 * MIN), null, "away too long");
assert.equal(readWritten(written({ at: 2 * MIN }), "ama", MIN), null, "the clock went back");
assert.equal(readWritten(written(), "kofi", MIN), null, "someone else's page");
for (const bad of [null, "", "{", "[]", written({ place: "https://x" }), written({ at: "0" })]) assert.equal(readWritten(bad, "ama", MIN), null, String(bad));
assert.equal(readFileSync(new URL("../../outsider/lib/comeBackStore.ts", import.meta.url), "utf8"), readFileSync(new URL("./comeBackStore.ts", import.meta.url), "utf8"));
assert.equal(readFileSync(new URL("../../outsider/lib/comeBack.ts", import.meta.url), "utf8"), readFileSync(new URL("./comeBack.ts", import.meta.url), "utf8"));
console.log("comeBack ok");
