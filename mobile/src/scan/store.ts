import * as Crypto from "expo-crypto";
import * as SQLite from "expo-sqlite";
import { openList, type LocalScan, type ScanList, type ScanStatus, type SignedList, type SyncResult } from "./core";

/**
 * The phone's door state in SQLite: the signed scan lists (re-verified on every read) and this
 * phone's scans, the pending ones being the sync queue. Survives the app being killed offline.
 */

// The scan-list signing key's public half, pinned in the app (`uv run python -m
// app.services.scanlist` prints it). Only a development build falls back to the api's
// development key: a release build without the key has offline scanning off, and says so.
const DEV_KEY = "Aq9YR45XX3fGV5FH436XIfXtkYEYOtIXzG8BAIsBlLo=";
export const SCAN_LIST_KEY: string | null = process.env.EXPO_PUBLIC_SCAN_LIST_KEY || (__DEV__ ? DEV_KEY : null);
const open = (signed: SignedList) => (SCAN_LIST_KEY ? openList(signed, SCAN_LIST_KEY) : null);

let opened: Promise<SQLite.SQLiteDatabase> | null = null;

function db(): Promise<SQLite.SQLiteDatabase> {
  opened ??= (async () => {
    const d = await SQLite.openDatabaseAsync("door.db");
    await d.execAsync(`
      PRAGMA journal_mode = WAL;
      CREATE TABLE IF NOT EXISTS lists (
        show_id TEXT PRIMARY KEY, payload TEXT NOT NULL, signature TEXT NOT NULL, key_id TEXT NOT NULL,
        fetched_at TEXT NOT NULL, admitted INTEGER);
      CREATE TABLE IF NOT EXISTS scans (
        client_scan_id TEXT PRIMARY KEY, show_id TEXT NOT NULL, ticket_id TEXT NOT NULL, seat TEXT NOT NULL,
        name TEXT NOT NULL, scanned_at TEXT NOT NULL, status TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS scans_show ON scans (show_id);
      CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
    `);
    return d;
  })();
  return opened;
}

/** A name for this phone in the flagged list, made once. */
export async function deviceId(): Promise<string> {
  const d = await db();
  const row = await d.getFirstAsync<{ v: string }>("SELECT v FROM meta WHERE k = 'device'");
  if (row) return row.v;
  const id = `phone-${Crypto.randomUUID().slice(0, 8)}`;
  await d.runAsync("INSERT OR IGNORE INTO meta (k, v) VALUES ('device', ?)", id);
  return id;
}

export const newScanId = () => Crypto.randomUUID();

export async function saveList(showId: string, signed: SignedList, admitted: number | null): Promise<ScanList | null> {
  const list = open(signed);
  if (!list || list.show.id !== showId) return null; // never keep a list that doesn't verify
  await (await db()).runAsync(
    "INSERT OR REPLACE INTO lists (show_id, payload, signature, key_id, fetched_at, admitted) VALUES (?, ?, ?, ?, ?, ?)",
    showId, signed.payload, signed.signature, signed.key_id, new Date().toISOString(), admitted,
  );
  return list;
}

export type Saved = { list: ScanList; fetchedAt: string; admitted: number | null };

export async function loadList(showId: string): Promise<Saved | null> {
  const row = await (await db()).getFirstAsync<SignedList & { fetched_at: string; admitted: number | null }>(
    "SELECT * FROM lists WHERE show_id = ?",
    showId,
  );
  const list = row && open(row);
  return list ? { list, fetchedAt: row.fetched_at, admitted: row.admitted } : null;
}

export async function setAdmitted(showId: string, admitted: number): Promise<void> {
  await (await db()).runAsync("UPDATE lists SET admitted = ? WHERE show_id = ?", admitted, showId);
}

export async function scansFor(showId: string): Promise<LocalScan[]> {
  return (await db()).getAllAsync<LocalScan>("SELECT * FROM scans WHERE show_id = ? ORDER BY scanned_at", showId);
}

export async function pendingScans(limit = 200): Promise<LocalScan[]> {
  return (await db()).getAllAsync<LocalScan>("SELECT * FROM scans WHERE status = 'pending' ORDER BY scanned_at LIMIT ?", limit);
}

export async function addScan(s: LocalScan): Promise<void> {
  await (await db()).runAsync(
    "INSERT INTO scans (client_scan_id, show_id, ticket_id, seat, name, scanned_at, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
    s.client_scan_id, s.show_id, s.ticket_id, s.seat, s.name, s.scanned_at, s.status,
  );
}

export async function applyResults(results: SyncResult[]): Promise<void> {
  const d = await db();
  await d.withTransactionAsync(async () => {
    for (const r of results)
      await d.runAsync("UPDATE scans SET status = ? WHERE client_scan_id = ?", r.status satisfies ScanStatus, r.client_scan_id);
  });
}

/** Shows with a saved list, newest first: the door's choices when today's board can't load. */
export async function savedShows(): Promise<ScanList["show"][]> {
  const rows = await (await db()).getAllAsync<SignedList>("SELECT payload, signature, key_id FROM lists");
  return rows
    .map((r) => open(r)?.show)
    .filter((s): s is ScanList["show"] => !!s)
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
}

/** The demo door was reset: this phone forgets its scans of that show too. */
export async function forgetScans(showId: string): Promise<void> {
  await (await db()).runAsync("DELETE FROM scans WHERE show_id = ?", showId);
}

/** Sign-out: the next person on this phone doesn't get the last one's lists, scans or customers. */
export async function clearDoor(): Promise<void> {
  await (await db()).execAsync("DELETE FROM lists; DELETE FROM scans;");
}

export async function pendingCount(): Promise<number> {
  const row = await (await db()).getFirstAsync<{ n: number }>("SELECT COUNT(*) AS n FROM scans WHERE status = 'pending'");
  return row?.n ?? 0;
}
