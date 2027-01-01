import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Android copies an app's own files to the person's Google account unless the app says no.
for (const app of ["family", "outsider", "familyai"]) {
  const { expo } = JSON.parse(readFileSync(new URL(`../../${app}/app.json`, import.meta.url), "utf8"));
  assert.equal(expo.android.allowBackup, false, `${app} lets Android copy its data off the phone`);
}
