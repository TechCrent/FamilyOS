// Batch 12.5: the family app's screens never show in the phone's
// recent-apps view. Android 13+ shows a blank card instead of a picture of the app. Screenshots stay
// allowed everywhere except the vault, which blocks them itself (expo-screen-capture).
const { withMainActivity } = require("expo/config-plugins");

const LINE = "    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) setRecentsScreenshotEnabled(false)";

module.exports = function withHiddenRecents(config) {
  return withMainActivity(config, (mod) => {
    let src = mod.modResults.contents;
    if (!src.includes("setRecentsScreenshotEnabled")) {
      src = src.replace(/super\.onCreate\((null|savedInstanceState)\)\n/, (m) => `${m}${LINE}\n`);
      if (!src.includes("import android.os.Build")) src = src.replace("import android.os.Bundle", "import android.os.Build\nimport android.os.Bundle");
    }
    mod.modResults.contents = src;
    return mod;
  });
};
