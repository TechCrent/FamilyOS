import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { forgetPlace, keepPlace, placeFrom, takePlace } from "./comeBack.ts";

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
assert.equal(readFileSync(new URL("../../outsider/lib/comeBack.ts", import.meta.url), "utf8"), readFileSync(new URL("./comeBack.ts", import.meta.url), "utf8"));
console.log("comeBack ok");
