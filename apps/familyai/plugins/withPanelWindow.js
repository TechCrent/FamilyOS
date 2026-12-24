// The floating panel appears over whatever is open, with no white flash first.
//
// Android normally shows a placeholder window (the theme's white background, or a picture of the app) while an app
// opens. FamilyAI's window is see-through by theme and that placeholder is turned off, so the panel simply appears.
// When the full app opens, the voice module turns the window solid black at once (modules/voice VoicePackage.kt).
const { withAndroidStyles } = require("expo/config-plugins");

const ITEMS = {
  "android:windowIsTranslucent": "true",
  "android:windowBackground": "@android:color/transparent",
  "android:windowDisablePreview": "true",
};

function setItems(style) {
  style.item = (style.item || []).filter((i) => !(i.$.name in ITEMS));
  for (const [name, value] of Object.entries(ITEMS)) style.item.push({ $: { name }, _: value });
}

module.exports = function withPanelWindow(config) {
  return withAndroidStyles(config, (cfg) => {
    for (const style of cfg.modResults.resources.style || []) {
      if (style.$.name === "AppTheme" || style.$.name === "Theme.App.SplashScreen") setItems(style);
    }
    return cfg;
  });
};
