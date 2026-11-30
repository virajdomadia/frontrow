import * as SQLite from "expo-sqlite";
import { call, type Schemas } from "@/lib/api";
import { walletList } from "./core";

type Bundle = Schemas["TicketBundle"];

/**
 * The wallet on the phone (SQLite): each order's tickets as the api last gave them, QR tokens
 * included, so a ticket opens and scans with no signal. Cleared on sign-out.
 */
let opened: Promise<SQLite.SQLiteDatabase> | null = null;
function db() {
  opened ??= (async () => {
    const d = await SQLite.openDatabaseAsync("wallet.db");
    await d.execAsync("CREATE TABLE IF NOT EXISTS wallet (order_id TEXT PRIMARY KEY, bundle TEXT NOT NULL, saved_at TEXT NOT NULL)");
    return d;
  })();
  return opened;
}

export type Kept = Bundle & { saved_at: string };

export async function keep(b: Bundle): Promise<void> {
  if (b.order.status !== "paid") return;
  await (await db()).runAsync("INSERT OR REPLACE INTO wallet (order_id, bundle, saved_at) VALUES (?, ?, ?)", b.order.id, JSON.stringify(b), new Date().toISOString());
}

export async function kept(orderId: string): Promise<Kept | null> {
  const row = await (await db()).getFirstAsync<{ bundle: string; saved_at: string }>("SELECT bundle, saved_at FROM wallet WHERE order_id = ?", orderId);
  return row ? { ...(JSON.parse(row.bundle) as Bundle), saved_at: row.saved_at } : null;
}

/** Everything saved, split for the Tickets tab; shows long over are deleted on the way. */
export async function wallet(now = new Date()) {
  const d = await db();
  const rows = await d.getAllAsync<{ bundle: string; saved_at: string }>("SELECT bundle, saved_at FROM wallet");
  const w = walletList(rows.map((r) => ({ ...(JSON.parse(r.bundle) as Bundle), saved_at: r.saved_at })), now);
  for (const id of w.drop) await d.runAsync("DELETE FROM wallet WHERE order_id = ?", id);
  return w;
}

/** Online: save every upcoming order's tickets, so they're on the phone before the show. */
export async function saveUpcoming(token: string | null, orderIds: string[]): Promise<void> {
  for (const id of orderIds) {
    if (await kept(id)) continue;
    await call<Bundle>(`/tickets/${id}`, { token }).then(keep).catch(() => undefined);
  }
}

export async function clearWallet(): Promise<void> {
  await (await db()).runAsync("DELETE FROM wallet");
}
