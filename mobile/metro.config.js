// expo-sqlite on web (expo start --web) runs on wasm and needs cross-origin isolation (SDK 58 docs).
const path = require("node:path");
const { getDefaultConfig } = require("expo/metro-config");

const config = getDefaultConfig(__dirname);
// The seat map, hold and calendar logic are the website's own pure files, shared as is.
config.watchFolders = ["../web/src/components", "../web/src/lib"].map((p) => path.resolve(__dirname, p));
config.resolver.assetExts.push("wasm");
config.server.enhanceMiddleware = (middleware) => (req, res, next) => {
  res.setHeader("Cross-Origin-Embedder-Policy", "credentialless");
  res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
  return middleware(req, res, next);
};
module.exports = config;
