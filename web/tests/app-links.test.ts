/** lib/app-links.ts: the landing's "Get the app" section shows only once a real link is set. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { appLinks } from "../src/lib/app-links.ts";

test("hidden until a link exists", () => {
  assert.equal(appLinks({}), null);
  assert.equal(appLinks({ APP_EXPO_GO_URL: "  ", APP_APK_URL: "" }), null);
});

test("junk or unsafe links don't count", () => {
  assert.equal(appLinks({ APP_APK_URL: "javascript:alert(1)" }), null);
  assert.equal(appLinks({ APP_APK_URL: "http://expo.dev/x" }), null);
  assert.equal(appLinks({ APP_EXPO_GO_URL: "not a url" }), null);
});

test("the QR prefers the Expo Go link, else the APK page", () => {
  const go = "exp://u.expo.dev/abc?channel-name=preview";
  const apk = "https://expo.dev/accounts/x/projects/frontrow/builds/1";
  assert.deepEqual(appLinks({ APP_EXPO_GO_URL: go, APP_APK_URL: apk }), { expoGo: go, apk, qr: go });
  assert.deepEqual(appLinks({ APP_APK_URL: apk }), { expoGo: null, apk, qr: apk });
});
