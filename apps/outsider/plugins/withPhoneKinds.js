// Each release file holds the parts for one kind of phone (docs/releases/building.md). `reactNativeArchitectures` alone
// only limits what is compiled here; the ready-made libraries still arrived for every kind, computer emulators included.
// This makes the app keep only the kinds asked for. Unlike android.injected.build.abi it doesn't make a testOnly file.
const { withAppBuildGradle } = require("expo/config-plugins");

const MARK = "// fos-phone-kinds";

const FILTER = `    defaultConfig {
        ${MARK}
        ndk {
            abiFilters(*((findProperty("reactNativeArchitectures") ?: "armeabi-v7a,arm64-v8a,x86,x86_64").toString().split(",")*.trim()))
        }`;

function applyPhoneKinds(src) {
  if (src.includes(MARK)) return src;
  const out = src.replace(/^    defaultConfig \{/m, FILTER);
  if (!out.includes(MARK)) throw new Error("withPhoneKinds: android/app/build.gradle didn't look as expected; update the plugin.");
  return out;
}

module.exports = function withPhoneKinds(config) {
  return withAppBuildGradle(config, (mod) => {
    mod.modResults.contents = applyPhoneKinds(mod.modResults.contents);
    return mod;
  });
};
module.exports.applyPhoneKinds = applyPhoneKinds;
