import assert from "node:assert/strict";
import { test } from "node:test";
import nacl from "tweetnacl";
import { applySync, counts, decide, openList, signOutBlock, tokenHash, type LocalScan, type ScanList } from "../src/scan/core.ts";

const b64 = (u: Uint8Array) => btoa(String.fromCharCode(...u));
const keys = nacl.sign.keyPair.fromSeed(new Uint8Array(32).fill(7));
const PUB = b64(keys.publicKey);

function signed(list: ScanList) {
  const payload = JSON.stringify(list);
  return { payload, signature: b64(nacl.sign.detached(new TextEncoder().encode(payload), keys.secretKey)), key_id: "k" };
}

const list: ScanList = {
  v: 1,
  show: { id: "show-1", film: "Ramayana: Part 1", starts_at: "2026-11-30T14:00:00Z", screen: "Screen 1", cinema: "Orbit" },
  issued_at: "2026-11-30T13:00:00Z",
  valid_until: "2026-11-30T23:00:00Z",
  sold: 3,
  tickets: [
    { id: "t1", h: tokenHash("qr-one"), seat: "F5", name: "Ananya K.", in_at: null },
    { id: "t2", h: tokenHash("qr-two"), seat: "F6", name: "Ananya K.", in_at: null },
    { id: "t3", h: tokenHash("qr-three"), seat: "A1", name: "Rohan M.", in_at: "2026-11-30T13:50:00Z" },
  ],
};
const now = new Date("2026-11-30T13:58:00Z");
const scanOf = (ticket_id: string, status: LocalScan["status"], id = ticket_id + status): LocalScan => ({
  client_scan_id: id, show_id: "show-1", ticket_id, seat: "", name: "", scanned_at: now.toISOString(), status,
});

test("the phone hashes a QR exactly as the api does", () => {
  // api: scanlist.token_hash("eyJ0aWNrZXQ.c2lnbmF0dXJl")
  assert.equal(tokenHash("eyJ0aWNrZXQ.c2lnbmF0dXJl"), "KK5BtBUM_mtINmlJnaBv0A");
});

test("a list signed by the api's dev key verifies with the pinned key", () => {
  const fromApi = { payload: '{"v":1}', signature: "R0sZRl1pSFM3VuKOEvQppAVy6Ftg+2/Q9H8KB/l0EZqHv1rO55/CDhEt9qR/kAbgzf8NxTGeFYswRf6IMCfvBw==", key_id: "983f671b5fae966d" };
  assert.deepEqual(openList(fromApi, "Aq9YR45XX3fGV5FH436XIfXtkYEYOtIXzG8BAIsBlLo="), { v: 1 });
});

test("an edited or foreign list is refused", () => {
  const good = signed(list);
  assert.equal(openList(good, PUB)?.tickets.length, 3);
  const extra = good.payload.replace('"sold":3', '"sold":4');
  assert.equal(openList({ ...good, payload: extra }, PUB), null);
  assert.equal(openList(good, b64(nacl.sign.keyPair().publicKey)), null);
  assert.equal(openList({ ...good, signature: "not base64!" }, PUB), null);
});

test("offline decisions: accept once per phone, refuse what the list already knows", () => {
  assert.equal(decide(list, [], "qr-one", now).result, "accept");
  assert.equal(decide(list, [], " qr-one\n", now).result, "accept"); // scanners add whitespace
  const mine = [scanOf("t1", "pending")];
  assert.equal(decide(list, mine, "qr-one", now).result, "used_here"); // same phone rescans: blocked
  assert.equal(decide(list, mine, "qr-two", now).result, "accept");
  assert.equal(decide(list, [], "qr-three", now).result, "already_in");
  assert.equal(decide(list, [], "forged", now).result, "not_on_list");
  assert.equal(decide(list, [], "qr-one", new Date("2026-12-01T00:00:00Z")).result, "list_expired");
});

test("pending is never counted as confirmed", () => {
  const mine = [scanOf("t1", "pending"), scanOf("t2", "pending")];
  assert.deepEqual(counts(list, mine), { confirmed: 1, pending: 2, flagged: 0, sold: 3 });

  // The server confirms one and flags the other (another phone let that ticket in first).
  const after = applySync(mine, [
    { client_scan_id: "t1pending", status: "confirmed" },
    { client_scan_id: "t2pending", status: "duplicate_flagged" },
  ]);
  assert.deepEqual(counts(list, after), { confirmed: 2, pending: 0, flagged: 1, sold: 3 });
  // The server's own count (other phones' scans too) wins when higher; pending stays apart.
  assert.deepEqual(counts(list, [scanOf("t2", "pending")], 3), { confirmed: 3, pending: 1, flagged: 0, sold: 3 });
});

test("a scan of a ticket the server already confirmed isn't pending twice", () => {
  const mine = [scanOf("t3", "pending")];
  assert.equal(counts(list, mine).pending, 0);
});

test("unsynced scans block a plain sign-out; only an explicit discard goes ahead", () => {
  assert.equal(signOutBlock(0, false), null);
  assert.equal(signOutBlock(2, false), "2 scans haven't synced yet. Connect to sync them before signing out.");
  assert.equal(signOutBlock(1, false), "1 scan hasn't synced yet. Connect to sync it before signing out.");
  assert.equal(signOutBlock(2, true), null); // "Sign out anyway and discard 2 scans", confirmed
});
