import assert from "node:assert/strict";
import { test } from "node:test";
import QRCode from "qrcode";
import { gesture, isTap, payClock, payMode, qrRuns, reminderAt, tillKey } from "../src/book/logic.ts";
import { pickTogether } from "../../web/src/components/booking/holds.ts";

const view = { w: 300, h: 300 };
const content = { x: 0, y: 0, w: 600, h: 600 };
const whole = { x: 0, y: 0, w: 600, h: 600 }; // the whole hall fits: scale 0.5

test("two fingers spreading zoom in about their midpoint", () => {
  const start = { box: whole, touches: [{ x: 100, y: 150 }, { x: 200, y: 150 }] };
  const box = gesture(start, [{ x: 50, y: 150 }, { x: 250, y: 150 }], view, content);
  assert.equal(box.w, 300); // twice the distance → twice the scale
  assert.equal(box.x + (150 / 300) * box.w, 300); // the point under the fingers stays put
});

test("one finger pans, and the hall never slides out of view", () => {
  const zoomed = { x: 200, y: 200, w: 200, h: 200 };
  const moved = gesture({ box: zoomed, touches: [{ x: 150, y: 150 }] }, [{ x: 120, y: 150 }], view, content);
  assert.equal(moved.x, 220); // dragged left 30 px at scale 1.5 → 20 layout units right
  const far = gesture({ box: zoomed, touches: [{ x: 0, y: 0 }] }, [{ x: -5000, y: 0 }], view, content);
  assert.equal(far.x, 400); // clamped to the right edge
  const out = gesture({ box: whole, touches: [{ x: 100, y: 150 }, { x: 200, y: 150 }] }, [{ x: 140, y: 150 }, { x: 160, y: 150 }], view, content);
  assert.deepEqual(out, whole); // can't zoom out past the whole hall
});

test("a tap is short and still; a drag isn't", () => {
  assert.equal(isTap(3, 4, 120), true);
  assert.equal(isTap(12, 0, 120), false);
  assert.equal(isTap(0, 0, 900), false);
});

test("the phone pays with the native SDK, checkout.js on web, or the website from Expo Go", () => {
  assert.equal(payMode("demo", "android", true), "demo");
  assert.equal(payMode("razorpay", "android", true), "native");
  assert.equal(payMode("razorpay", "android", false), "browser");
  assert.equal(payMode("razorpay", "web", false), "web");
});

test("the QR runs cover exactly the dark modules", () => {
  const qr = QRCode.create("eyJ0aWNrZXQ.c2lnbmF0dXJl", { errorCorrectionLevel: "M" });
  const n = qr.modules.size;
  const dark = (x: number, y: number) => !!qr.modules.get(y, x);
  const runs = qrRuns(n, dark);
  let count = 0;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) count += dark(x, y) ? 1 : 0;
  assert.equal(runs.reduce((s, r) => s + r.w, 0), count);
  assert.ok(runs.length < count); // merged: fewer views than modules
  for (const r of runs) for (let i = 0; i < r.w; i++) assert.ok(dark(r.x + i, r.y));
});

test("'how many seats' picking is the web's own (shared holds.ts)", () => {
  assert.deepEqual(pickTogether(["a", "b", "c", "d"], "b", 3, (id) => id !== "d"), ["a", "b", "c"]);
});

test("the hold reminder fires 2 minutes before the hold ends, on the phone's clock", () => {
  const now = Date.parse("2026-11-30T14:00:00Z");
  assert.equal(reminderAt("2026-11-30T14:10:00Z", now)?.toISOString(), "2026-11-30T14:08:00.000Z");
  // the server's clock runs 30 s ahead of the phone's
  assert.equal(reminderAt("2026-11-30T14:10:00Z", now, 30_000)?.toISOString(), "2026-11-30T14:07:30.000Z");
  assert.equal(reminderAt("2026-11-30T14:01:30Z", now), null); // under 2 minutes left: too late
  assert.equal(reminderAt("garbage", now), null);
});

test("a counter sale retried with the same seats reuses its key; new seats get a new one", () => {
  let n = 0;
  const fresh = () => `key${++n}aaaaa`;
  const first = tillKey(null, ["b", "a"], fresh);
  assert.equal(first.key, "key1aaaaa");
  assert.equal(tillKey(first, ["a", "b"], fresh), first); // the answer was lost: same sale again
  assert.equal(tillKey(first, ["a", "c"], fresh).key, "key2aaaaa");
});

test("the pay screen counts down the seat hold, not the longer pay window", () => {
  const t0 = Date.parse("2026-12-01T10:00:00Z");
  const order = { status: "pending", hold_expires_at: "2026-12-01T10:10:00Z", pay_by: "2026-12-01T10:15:00Z" };
  assert.deepEqual(payClock(order, t0), { phase: "held", left: 600_000 });
  assert.deepEqual(payClock(order, t0 + 12 * 60_000), { phase: "lapsed", left: 180_000 }); // hold gone, can still pay
  assert.deepEqual(payClock({ ...order, hold_expires_at: null }, t0), { phase: "lapsed", left: 900_000 }); // no hold known: no promise
  assert.deepEqual(payClock(order, t0 + 16 * 60_000), { phase: "closed", left: 0 });
  assert.deepEqual(payClock({ ...order, status: "paid" }, t0), { phase: "closed", left: 0 });
});
