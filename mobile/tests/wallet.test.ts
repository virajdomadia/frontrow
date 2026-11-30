import assert from "node:assert/strict";
import { test } from "node:test";
import { calendarLink, walletList, type Saved } from "../src/wallet/core.ts";

const saved = (id: string, starts: string, ends: string): Saved => ({
  order: {
    id,
    seats: [{ label: "F5" }, { label: "F6" }],
    show: { starts_at: starts, ends_at: ends, film: { title: "Ramayana: Part 1" }, cinema: { name: "Orbit Cinemas", address: "100 Feet Rd, Indiranagar" }, screen_name: "Screen 1" },
  },
  tickets: [{ id: "t1", label: "F5", qr_token: "qr" }],
});
const now = new Date("2026-11-30T12:00:00Z");

test("upcoming soonest first, a show that just ended stays two days, older ones go", () => {
  const later = saved("later", "2026-12-02T14:00:00Z", "2026-12-02T17:00:00Z");
  const soon = saved("soon", "2026-11-30T14:00:00Z", "2026-11-30T17:00:00Z");
  const playing = saved("playing", "2026-11-30T10:00:00Z", "2026-11-30T13:00:00Z"); // on now: still upcoming
  const yesterday = saved("yesterday", "2026-11-29T14:00:00Z", "2026-11-29T17:00:00Z");
  const old = saved("old", "2026-11-20T14:00:00Z", "2026-11-20T17:00:00Z");
  const w = walletList([later, old, soon, yesterday, playing], now);
  assert.deepEqual(w.upcoming.map((x) => x.order.id), ["playing", "soon", "later"]);
  assert.deepEqual(w.recent.map((x) => x.order.id), ["yesterday"]);
  assert.deepEqual(w.drop, ["old"]);
});

test("add to calendar: the show's times, cinema and seats", () => {
  const url = new URL(calendarLink(saved("o1", "2026-11-30T14:00:00Z", "2026-11-30T17:15:00Z"), "https://frontrow.virajdomadia.com"));
  assert.equal(url.searchParams.get("text"), "Ramayana: Part 1");
  assert.equal(url.searchParams.get("dates"), "20261130T140000Z/20261130T171500Z");
  assert.equal(url.searchParams.get("location"), "Orbit Cinemas, 100 Feet Rd, Indiranagar");
  assert.match(url.searchParams.get("details") ?? "", /seats F5, F6\nhttps:\/\/frontrow\.virajdomadia\.com\/tickets\/o1/);
});
