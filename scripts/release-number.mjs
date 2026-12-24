// Raises the Android build number (versionCode) of the family app, Family Circle and FamilyAI together,
// and optionally sets a new version name. Android only installs an update over an app whose build number is higher.
//
//   node scripts/release-number.mjs          -> build number + 1 in all three apps
//   node scripts/release-number.mjs 1.1.0    -> also sets the version name to 1.1.0
//
// Run it once before building the release APKs, then commit the three app.json files.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

export const APPS = ["family", "outsider", "familyai"];

// Builds made before numbering had no versionCode, which Android treats as 1.
const FIRST_UNNUMBERED = 1;

export function nextRelease(expo, version) {
  if (version !== undefined && !/^\d+\.\d+\.\d+$/.test(version)) {
    throw new Error(`The version name must look like x.y.z, for example 1.1.0 (got "${version}").`);
  }
  const current = expo.android?.versionCode ?? FIRST_UNNUMBERED;
  return {
    ...expo,
    version: version ?? expo.version,
    android: { ...expo.android, versionCode: current + 1 },
  };
}

function main() {
  const root = join(dirname(fileURLToPath(import.meta.url)), "..");
  const version = process.argv[2];
  for (const app of APPS) {
    const file = join(root, "apps", app, "app.json");
    const json = JSON.parse(readFileSync(file, "utf8"));
    json.expo = nextRelease(json.expo, version);
    writeFileSync(file, JSON.stringify(json, null, 2) + "\n");
    console.log(`${app}: version ${json.expo.version}, build ${json.expo.android.versionCode}`);
  }
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) main();
