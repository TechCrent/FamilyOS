// When the phone's text size changes, Android restarts the screen but React Native keeps drawing text
// at the size it read first, so everything stays too big or too small until the app is closed.
// Reading the display again as the screen starts keeps text at the phone's own setting.
const { withMainActivity } = require("expo/config-plugins");

const LINE = "    com.facebook.react.uimanager.DisplayMetricsHolder.initDisplayMetrics(applicationContext)";

module.exports = function withTextSize(config) {
  return withMainActivity(config, (mod) => {
    const src = mod.modResults.contents;
    if (!src.includes("DisplayMetricsHolder")) {
      const next = src.replace(/^( *)super\.onCreate\((null|savedInstanceState)\)/m, (m) => `${LINE}\n${m}`);
      if (next === src) throw new Error("withTextSize: super.onCreate not found in MainActivity");
      mod.modResults.contents = next;
    }
    return mod;
  });
};
