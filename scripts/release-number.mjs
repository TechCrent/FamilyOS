// Raises the Android build number (versionCode) of the family app, Family Circle and FamilyAI together,
// and optionally sets a new version name. Android only installs an update over an app whose build number is higher.
//
//   node scripts/release-number.mjs          -> build number + 1 in all three apps
//   node scripts/release-number.mjs 1.1.0    -> also sets the version to 1.1.0, here and in every package.json
//
// Run it once for each version, then commit the files it changed.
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

/** A package.json or package-lock.json with the new version. A lock file holds it twice. */
export function withVersion(json, version) {
  const out = { ...json, version };
  if (json.packages?.[""]) out.packages = { ...json.packages, "": { ...json.packages[""], version } };
  return out;
}

const PACKAGES = ["package.json", ...["console", ...APPS].flatMap((app) => [`apps/${app}/package.json`, `apps/${app}/package-lock.json`])];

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
  if (version === undefined) return;
  for (const name of PACKAGES) {
    const file = join(root, name);
    writeFileSync(file, JSON.stringify(withVersion(JSON.parse(readFileSync(file, "utf8")), version), null, 2) + "\n");
  }
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) main();
