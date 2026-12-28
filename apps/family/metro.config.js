// The Android build uses Expo's usual settings. For the web (ADR 0007) two phone-only libraries are swapped.
const path = require("path");
const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);
const WEB = {
  "expo-secure-store": path.join(__dirname, "web/preferences.ts"),
  "react-native-libsodium": path.join(__dirname, "web/noSodium.ts"),
};
const usual = config.resolver.resolveRequest;
config.resolver.resolveRequest = (context, name, platform) => {
  if (platform === "web" && WEB[name]) return { type: "sourceFile", filePath: WEB[name] };
  return (usual || context.resolveRequest)(context, name, platform);
};

module.exports = config;
