// Release builds are signed with the release key, not the debug key. The family app, the Circle app and the AI
// app share it: the link service between the family app and the AI app needs that, and so does the one-app-per-phone
// check (Android gives apps signed with one key the same id).
//
// Gradle reads the key's settings at build time from a file outside the project, made by
// deploy/android/make-release-key.ps1:
//   FOS_SIGNING_PROPERTIES (environment), or by default ~/keys/family-signing.properties
// The file holds the password: no AI agent opens it (AGENTS.md). Without it a release build stops with a
// clear message; debug builds are unaffected.
const { withAppBuildGradle } = require("expo/config-plugins");

const MARK = "// fos-release-signing";

const LOAD = `${MARK}
def fosSigningFile = file(System.getenv("FOS_SIGNING_PROPERTIES") ?: "\${System.getProperty('user.home')}/keys/family-signing.properties")
def fosSigning = new Properties()
if (fosSigningFile.exists()) { fosSigningFile.withInputStream { fosSigning.load(it) } }
gradle.taskGraph.whenReady { graph ->
    if (!fosSigningFile.exists() && graph.allTasks.any { it.name.toLowerCase().contains("release") }) {
        throw new GradleException("Release builds need the release key settings at \${fosSigningFile}. Run deploy/android/make-release-key.ps1 first.")
    }
}

android {`;

const CONFIG = `    signingConfigs {
        release {
            if (fosSigningFile.exists()) {
                storeFile file(fosSigning['storeFile'])
                storePassword fosSigning['storePassword']
                keyAlias fosSigning['keyAlias']
                keyPassword fosSigning['keyPassword']
            }
        }`;

function applySigning(src) {
  if (src.includes(MARK)) return src;
  let out = src.replace(/^android \{/m, LOAD);
  out = out.replace(/^    signingConfigs \{/m, CONFIG);
  // Only the release build type switches; debug keeps the debug key.
  out = out.replace(
    /(\n        release \{\n(?:\s*\/\/[^\n]*\n)*)\s*signingConfig signingConfigs\.debug/,
    "$1            signingConfig signingConfigs.release",
  );
  if (!out.includes("signingConfig signingConfigs.release") || !out.includes(MARK)) {
    throw new Error("withReleaseSigning: android/app/build.gradle didn't look as expected; update the plugin.");
  }
  return out;
}

module.exports = function withReleaseSigning(config) {
  return withAppBuildGradle(config, (mod) => {
    mod.modResults.contents = applySigning(mod.modResults.contents);
    return mod;
  });
};
module.exports.applySigning = applySigning;
