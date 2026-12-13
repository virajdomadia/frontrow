/** lib/activity.ts — timed polls stop in a hidden tab and in one nobody has touched for a while. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { IDLE_MS, wanted } from "../src/lib/activity.ts";

test("a visible tab in use polls", () => {
  assert.equal(wanted(true, 1_000, 1_000 + IDLE_MS), true);
});

test("a hidden tab never polls", () => {
  assert.equal(wanted(false, 1_000, 1_000), false);
});

test("a visible tab nobody has touched for IDLE_MS stops polling", () => {
  assert.equal(wanted(true, 1_000, 1_001 + IDLE_MS), false);
});
