module.exports = function (api) {
  api.cache(true);
  return {
    // expo-router's transform is part of babel-preset-expo since SDK 50; the old plugin is deprecated.
    presets: ["babel-preset-expo"],
  };
};
