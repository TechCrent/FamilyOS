// Adds FamilyAI's own phone notices to the native build. app.json stays the main config.
// Drop the Firebase project's google-services.json next to this file before a release build; it is picked up
// automatically and kept out of git. Without it (or without an EAS projectId in app.json) push stays quietly off:
// the notices FamilyAI makes on the phone itself still work.
const fs = require("fs");
const path = require("path");

module.exports = ({ config }) => {
  const plugins = [...(config.plugins || [])];
  if (!plugins.some((p) => (Array.isArray(p) ? p[0] : p) === "expo-notifications")) plugins.push("expo-notifications");
  const android = { ...(config.android || {}) };
  if (fs.existsSync(path.join(__dirname, "google-services.json"))) android.googleServicesFile = "./google-services.json";
  return { ...config, plugins, android };
};
