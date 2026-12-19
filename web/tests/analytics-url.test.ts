/** lib/analytics-url.ts: what Vercel Web Analytics may see of an address. No ids, no query. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { cleanUrl } from "../src/lib/analytics-url.ts";

const ID = "0b9f6a52-3c1d-4e8f-9a70-5d2c8e1f4b36";
const clean = (path: string) => cleanUrl(`https://frontrow.example${path}`).replace("https://frontrow.example", "");

test("query strings and hashes are dropped", () => {
  assert.equal(clean(`/app-pay?order=${ID}&token=secret&back=frontrow://pay`), "/app-pay");
  assert.equal(clean("/staff/bookings?q=asha@example.com"), "/staff/bookings");
  assert.equal(clean(`/sign-in?next=%2Fcheckout%2F${ID}#main`), "/sign-in");
  assert.equal(clean("/#app"), "/");
});

test("every record id in a route becomes [id]", () => {
  for (const [path, want] of [
    [`/book/${ID}`, "/book/[id]"],
    [`/checkout/${ID}`, "/checkout/[id]"],
    [`/tickets/${ID}`, "/tickets/[id]"],
    [`/tickets/${ID}/calendar.ics`, "/tickets/[id]/calendar.ics"],
    [`/owner/checkin/${ID}`, "/owner/checkin/[id]"],
    [`/owner/cinemas/${ID}`, "/owner/cinemas/[id]"],
    [`/owner/cinemas/${ID}/screens/new`, "/owner/cinemas/[id]/screens/new"],
    [`/owner/screens/${ID}`, "/owner/screens/[id]"],
    [`/owner/shows/${ID}/bookings`, "/owner/shows/[id]/bookings"],
    [`/staff/films/${ID}`, "/staff/films/[id]"],
  ])
    assert.equal(clean(path), want);
});

test("mistyped addresses don't leak: any value after a record route, and a uuid anywhere", () => {
  assert.equal(clean("/tickets/FR-7K2Q"), "/tickets/[id]");
  assert.equal(clean(`/Ticket/${ID.toUpperCase()}/x`), "/Ticket/[id]/x");
});

test("public pages stay readable", () => {
  for (const path of ["/", "/movies", "/movies/dhurandhar-2", "/movies/dhurandhar-2/shows", "/my-tickets", "/owner/cinemas/new", "/owner/shows/new", "/owner/shows", "/staff/films/new"])
    assert.equal(clean(path), path);
});

test("a bare path works too", () => {
  assert.equal(cleanUrl(`/tickets/${ID}/typo`), "/tickets/[id]/typo");
});
