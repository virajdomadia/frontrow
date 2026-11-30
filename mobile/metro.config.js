// expo-sqlite on web (expo start --web) runs on wasm and needs cross-origin isolation (SDK 58 docs).
const path = require("node:path");
const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);
// The seat map and hold logic are the website's own pure files (web/src/components), shared as is.
config.watchFolders = [path.resolve(__dirname, "../web/src/components")];
config.resolver.assetExts.push("wasm");
config.server.enhanceMiddleware = (middleware) => (req, res, next) => {
  res.setHeader("Cross-Origin-Embedder-Policy", "credentialless");
  res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
  return middleware(req, res, next);
};
module.exports = config;
