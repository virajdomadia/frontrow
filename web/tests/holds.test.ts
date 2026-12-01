/** components/booking/holds.ts — the client's side of the hold engine (F2). */
import assert from "node:assert/strict";
import { test } from "node:test";
import { clockOffset, mmss, pickTogether, reconcile, remainingMs, takenNames } from "../src/components/booking/holds.ts";

test("mm:ss never shows a negative or fractional second", () => {
  assert.equal(mmss(600_000), "10:00");
  assert.equal(mmss(59_001), "01:00"); // ceil: 59.001 s left still reads 1:00
  assert.equal(mmss(1), "00:01");
  assert.equal(mmss(0), "00:00");
  assert.equal(mmss(-5_000), "00:00");
});

test("remaining time uses the server clock, not the device's", () => {
  // Server says it is 12:00:00 when the device thinks 12:00:30 → offset −30 s.
  const offset = clockOffset("2026-11-26T12:00:00Z", Date.parse("2026-11-26T12:00:30Z"));
  assert.equal(offset, -30_000);
  const deviceNow = Date.parse("2026-11-26T12:00:30Z");
  assert.equal(remainingMs("2026-11-26T12:10:00Z", deviceNow, offset), 600_000);
  assert.equal(remainingMs(null, deviceNow, offset), 0);
});

test("a poll adopts holds from another tab and drops lapsed ones", () => {
  const r = reconcile(["a", "b"], ["b", "c"], new Set(), new Set());
  assert.deepEqual(r.selected, ["b", "c"]);
  assert.deepEqual(r.lost, ["a"]);
});

test("in-flight taps win over a poll that predates them", () => {
  // "a" is being added (server doesn't know yet); "b" is being released (server still has it).
  const r = reconcile(["a", "b"], ["b"], new Set(["a"]), new Set(["b"]));
  assert.deepEqual(r.selected, ["a"]);
  assert.deepEqual(r.lost, []);
});

test("a 409 names the taken seats in hall order", () => {
  const names = new Map([
    ["s1", "F6"],
    ["s2", "F7"],
  ]);
  assert.equal(takenNames(["s2"], (id) => names.get(id) ?? id), "F7 was just taken");
  assert.equal(takenNames(["s1", "s2"], (id) => names.get(id) ?? id), "F6 and F7 were just taken");
  assert.equal(takenNames(["s1", "s2", "x"], (id) => names.get(id) ?? id), "F6, F7 and x were just taken");
});

test("how many seats: picks that many together, right first, then left", () => {
  const row = ["A1", "A2", "A3", "A4", "A5", "A6"];
  const free = (taken: string[]) => (id: string) => !taken.includes(id);
  assert.deepEqual(pickTogether(row, "A2", 3, free([])), ["A2", "A3", "A4"]);
  assert.deepEqual(pickTogether(row, "A5", 3, free([])), ["A4", "A5", "A6"]);
  assert.deepEqual(pickTogether(row, "A3", 4, free(["A5"])), ["A1", "A2", "A3", "A4"]);
  // A short run: take what's there; the rest are tapped one by one.
  assert.deepEqual(pickTogether(row, "A3", 4, free(["A2", "A5"])), ["A3", "A4"]);
  assert.deepEqual(pickTogether(row, "A3", 2, free(["A3"])), []);
  assert.deepEqual(pickTogether(row, "B1", 2, free([])), []);
});

test("how many seats: a group never spans the aisle", () => {
  const row = ["E9", "E10", "E11", "E12", "E13", "E14"]; // the aisle is between E11 and E12
  const aisle = (a: string, b: string) => [a, b].sort().join() === "E11,E12";
  const free = () => true;
  assert.deepEqual(pickTogether(row, "E10", 3, free, aisle), ["E9", "E10", "E11"]); // left, not across
  assert.deepEqual(pickTogether(row, "E11", 2, free, aisle), ["E10", "E11"]);
  assert.deepEqual(pickTogether(row, "E12", 4, free, aisle), ["E12", "E13", "E14"]); // short: the rest one by one
});
