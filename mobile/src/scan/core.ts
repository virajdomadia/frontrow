/**
 * Offline door scanning, the pure part (no React Native): open a signed scan list, decide a scan
 * with no network, and count honestly. Storage is in `store.ts`; the screen is `app/owner/door.tsx`.
 * Node runs the same file for the tests and for `scripts/two-scanners.ts`.
 *
 * - The list is the server's JSON `payload` string, signed with Ed25519. The phone checks the
 *   signature against the public key built into the app every time it opens the list, so an edited
 *   list (or one from somewhere else) is refused.
 * - The list holds a hash of each ticket's QR token, never the token: a copied list can't be
 *   turned back into tickets that open the door.
 * - Pending is never counted as confirmed: only the server confirms a scan.
 */
import nacl from "tweetnacl";

export type ListTicket = { id: string; h: string; seat: string; name: string; in_at: string | null };
export type ScanList = {
  v: 1;
  show: { id: string; film: string; starts_at: string; screen: string; cinema: string };
  issued_at: string;
  valid_until: string;
  sold: number;
  tickets: ListTicket[];
};
export type SignedList = { payload: string; signature: string; key_id: string };

export type ScanStatus = "pending" | "confirmed" | "duplicate_flagged" | "rejected";
export type LocalScan = {
  client_scan_id: string;
  show_id: string;
  ticket_id: string;
  seat: string;
  name: string;
  scanned_at: string;
  status: ScanStatus;
};

const b64 = (text: string) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const b64url = (bytes: Uint8Array) =>
  btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

/** The list's tickets, or null when the signature doesn't match `publicKey` (base64, 32 bytes). */
export function openList(signed: SignedList, publicKey: string): ScanList | null {
  try {
    const ok = nacl.sign.detached.verify(new TextEncoder().encode(signed.payload), b64(signed.signature), b64(publicKey));
    if (!ok) return null;
    const list = JSON.parse(signed.payload) as ScanList;
    return list.v === 1 ? list : null;
  } catch {
    return null;
  }
}

/** What the list stores per ticket: base64url(sha512(token))[:16 bytes], as `api/app/services/scanlist.py`. */
export function tokenHash(token: string): string {
  return b64url(nacl.hash(new TextEncoder().encode(token.trim())).slice(0, 16));
}

export type Decision =
  | { result: "accept"; ticket: ListTicket }
  | { result: "used_here"; ticket: ListTicket; at: string }
  | { result: "already_in"; ticket: ListTicket; at: string }
  | { result: "not_on_list" }
  | { result: "list_expired" };

/** Decide a scan with no network. `mine` = this phone's scans for the show. */
export function decide(list: ScanList, mine: LocalScan[], token: string, now: Date): Decision {
  if (now.getTime() > Date.parse(list.valid_until)) return { result: "list_expired" };
  const h = tokenHash(token);
  const ticket = list.tickets.find((t) => t.h === h);
  if (!ticket) return { result: "not_on_list" };
  const here = mine.find((s) => s.ticket_id === ticket.id && s.status !== "rejected");
  if (here) return { result: "used_here", ticket, at: here.scanned_at };
  if (ticket.in_at) return { result: "already_in", ticket, at: ticket.in_at };
  return { result: "accept", ticket };
}

export type Counts = { confirmed: number; pending: number; flagged: number; sold: number };

/**
 * The door counter. Confirmed = tickets the server has admitted (in the list when it was fetched,
 * this phone's synced scans, or the server's own latest count, whichever is highest). Pending =
 * this phone's provisional scans, never added to confirmed.
 */
export function counts(list: ScanList, mine: LocalScan[], serverAdmitted?: number | null): Counts {
  const known = new Set(list.tickets.filter((t) => t.in_at).map((t) => t.id));
  for (const s of mine) if (s.status === "confirmed") known.add(s.ticket_id);
  return {
    confirmed: Math.max(known.size, serverAdmitted ?? 0),
    pending: mine.filter((s) => s.status === "pending" && !known.has(s.ticket_id)).length,
    flagged: mine.filter((s) => s.status === "duplicate_flagged" || s.status === "rejected").length,
    sold: list.sold,
  };
}

export type SyncResult = { client_scan_id: string; status: Exclude<ScanStatus, "pending">; first_in_at?: string | null };

/** Apply the server's answers to this phone's queue; unknown ids are ignored. */
export function applySync(mine: LocalScan[], results: SyncResult[]): LocalScan[] {
  const by = new Map(results.map((r) => [r.client_scan_id, r.status]));
  return mine.map((s) => (by.has(s.client_scan_id) ? { ...s, status: by.get(s.client_scan_id)! } : s));
}

/**
 * Unsynced scans are real admissions: losing them could let a ticket in twice. A plain sign-out
 * is refused while any remain (the message says why); only a confirmed discard goes ahead.
 */
export function signOutBlock(pending: number, discard: boolean): string | null {
  if (pending === 0 || discard) return null;
  return pending === 1
    ? "1 scan hasn't synced yet. Connect to sync it before signing out."
    : `${pending} scans haven't synced yet. Connect to sync them before signing out.`;
}
