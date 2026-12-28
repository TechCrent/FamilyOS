// Run: node --test scripts/release-number.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { nextRelease, withVersion } from "./release-number.mjs";

test("an app with no build number gets 2, because builds so far were 1", () => {
  const out = nextRelease({ version: "0.1.0", android: { package: "x" } });
  assert.equal(out.android.versionCode, 2);
  assert.equal(out.version, "0.1.0");
});

test("the build number goes up by one", () => {
  const out = nextRelease({ version: "1.0.0", android: { versionCode: 7 } });
  assert.equal(out.android.versionCode, 8);
});

test("a new version name is set when given", () => {
  const out = nextRelease({ version: "0.1.0", android: { versionCode: 2 } }, "2.0.0");
  assert.equal(out.version, "2.0.0");
  assert.equal(out.android.versionCode, 3);
});

test("a version name that isn't x.y.z is refused", () => {
  assert.throws(() => nextRelease({ version: "0.1.0", android: {} }, "v2"), /x\.y\.z/);
});

test("the input is left unchanged and other settings are kept", () => {
  const input = { version: "0.1.0", name: "App", android: { package: "p", versionCode: 4 } };
  const out = nextRelease(input);
  assert.equal(input.android.versionCode, 4);
  assert.equal(out.android.package, "p");
  assert.equal(out.name, "App");
});

test("a lock file gets the version in both places, and nothing else changes", () => {
  const lock = { name: "a", version: "0.1.0", packages: { "": { version: "0.1.0", license: "Apache-2.0" }, "node_modules/b": { version: "3.0.0" } } };
  const out = withVersion(lock, "0.2.0");
  assert.equal(out.version, "0.2.0");
  assert.deepEqual(out.packages, { "": { version: "0.2.0", license: "Apache-2.0" }, "node_modules/b": { version: "3.0.0" } });
  assert.equal(lock.version, "0.1.0");
  assert.deepEqual(withVersion({ name: "a", version: "0.1.0" }, "0.2.0"), { name: "a", version: "0.2.0" });
});
