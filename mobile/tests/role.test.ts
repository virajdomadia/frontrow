import assert from "node:assert/strict";
import { test } from "node:test";
import { roleOf, type Me } from "../src/lib/api.ts";

const me = (over: Partial<Me>): Me => ({ id: "u", name: "A", email: "a@x.in", is_staff: false, is_demo: false, businesses: [], ...over });

test("a cinema account opens the owner tabs, staff the staff tab, anyone else the website note", () => {
  const biz = { id: "b", name: "Orbit", slug: "orbit", status: "verified" as const, role: "owner" };
  assert.equal(roleOf(me({ businesses: [biz], is_staff: true })), "owner");
  assert.equal(roleOf(me({ is_staff: true })), "staff");
  assert.equal(roleOf(me({})), "customer");
});
