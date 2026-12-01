/**
 * Two door phones, no phones needed: both download the signed scan list, go "offline", both let
 * in the same ticket, then sync in turn against a local api. Uses the app's own `src/scan/core.ts`.
 *
 *   (api)    uv run python -m scripts.rehearsal --api http://localhost:8000 --out ../rehearsal.json
 *   (mobile) node scripts/two-scanners.ts ../rehearsal.json
 *
 * Expect: phone A's scan confirmed, phone B's duplicate_flagged, the ticket counted once, and a
 * re-sent batch answering exactly as before.
 */
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { counts, decide, openList, type LocalScan, type ScanList, type SignedList, type SyncResult, applySync } from "../src/scan/core.ts";

const PINNED = process.env.EXPO_PUBLIC_SCAN_LIST_KEY ?? "Aq9YR45XX3fGV5FH436XIfXtkYEYOtIXzG8BAIsBlLo=";
const setup = JSON.parse(readFileSync(process.argv[2] ?? "../rehearsal.json", "utf8")) as {
  api: string;
  token: string;
  show_id: string;
  tickets: { id: string; seat: string; qr_token: string }[];
};

async function api<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(setup.api + path, {
    method: body ? "POST" : "GET",
    headers: { authorization: `Bearer ${setup.token}`, "content-type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${path}: ${res.status} ${await res.text()}`);
  return (await res.json()) as T;
}

class Phone {
  scans: LocalScan[] = [];
  name: string;
  list: ScanList;
  constructor(name: string, list: ScanList) {
    this.name = name;
    this.list = list;
  }
  scan(qr: string, at: Date) {
    const d = decide(this.list, this.scans, qr, at);
    if (d.result === "accept")
      this.scans.push({ client_scan_id: randomUUID(), show_id: this.list.show.id, ticket_id: d.ticket.id, seat: d.ticket.seat, name: d.ticket.name, scanned_at: at.toISOString(), status: "pending" });
    console.log(`  ${this.name} offline scan ${"ticket" in d ? d.ticket.seat : "?"}: ${d.result}`);
  }
  async sync() {
    const pending = this.scans.filter((s) => s.status === "pending");
    const body = { device: this.name, scans: pending.map(({ client_scan_id, show_id, ticket_id, scanned_at }) => ({ client_scan_id, show_id, ticket_id, scanned_at })) };
    const out = await api<{ results: SyncResult[]; shows: { admitted: number }[] }>("/checkins/sync", body);
    this.scans = applySync(this.scans, out.results);
    for (const r of out.results) console.log(`  ${this.name} sync ${r.client_scan_id.slice(0, 8)}: ${r.status}`);
    return { body, out };
  }
  counter(serverAdmitted?: number) {
    const c = counts(this.list, this.scans, serverAdmitted);
    return `${c.confirmed} in, confirmed · ${c.pending} pending sync · ${c.flagged} flagged · ${c.sold} sold`;
  }
}

const signed = await api<SignedList>(`/owner/shows/${setup.show_id}/scan-list`);
const list = openList(signed, PINNED);
if (!list) throw new Error("The scan list didn't verify against the pinned key");
const tampered = openList({ ...signed, payload: signed.payload.replace(/"sold":\d+/, '"sold":1') }, PINNED);
console.log(`Scan list for ${list.show.film}: ${list.tickets.length} tickets, signature ok; an edited copy ${tampered ? "VERIFIED (bad)" : "is refused"}.`);

const a = new Phone("phone-a", list);
const b = new Phone("phone-b", list);
const [t1, t2] = setup.tickets;
const now = Date.now();
console.log("\nBoth phones offline:");
a.scan(t1.qr_token, new Date(now - 120_000));
a.scan(t1.qr_token, new Date(now - 110_000)); // same phone: blocked
b.scan(t1.qr_token, new Date(now - 60_000)); // other phone: can't know, accepts provisionally
b.scan(t2.qr_token, new Date(now - 50_000));
a.scan("not-a-frontrow-ticket", new Date(now - 40_000));
console.log(`  phone-a counter: ${a.counter()}`);
console.log(`  phone-b counter: ${b.counter()}`);

console.log("\nBack online, phone B syncs first, then phone A:");
const first = await b.sync();
const second = await a.sync();
console.log(`  phone-a counter: ${a.counter(second.out.shows[0].admitted)}`);
console.log(`  phone-b counter: ${b.counter(second.out.shows[0].admitted)}`);

console.log("\nPhone B's answer was lost; it re-sends the same batch:");
const again = await api<{ results: SyncResult[] }>("/checkins/sync", first.body);
console.log(`  same answers: ${JSON.stringify(again.results) === JSON.stringify(first.out.results)}`);

const flagged = await api<{ admitted: number; flagged: { seat: string; device: string; status: string }[] }>(`/owner/shows/${setup.show_id}/flagged`);
console.log(`\nFlagged list: ${flagged.flagged.map((f) => `${f.seat} by ${f.device} (${f.status})`).join(", ") || "none"}`);
console.log(`Server says ${flagged.admitted} admitted for this show.`);
