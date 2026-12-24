// The family app and Family Circle never run on the same phone. Android 11+ hides other
// apps unless the manifest names them, so this names the other one: by package, and by its link scheme.
const { withAndroidManifest } = require("expo/config-plugins");

const PKG = "com.familyos.outsider";
const SCHEME = "familyos-outsider";

module.exports = function withOtherApp(config) {
  return withAndroidManifest(config, (mod) => {
    const manifest = mod.modResults.manifest;
    manifest.queries = manifest.queries || [];
    const already = JSON.stringify(manifest.queries).includes(SCHEME);
    if (!already) {
      manifest.queries.push({
        package: [{ $: { "android:name": PKG } }],
        intent: [{ action: [{ $: { "android:name": "android.intent.action.VIEW" } }], data: [{ $: { "android:scheme": SCHEME } }] }],
      });
    }
    return mod;
  });
};
