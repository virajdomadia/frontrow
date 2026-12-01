import { call, type Schemas } from "@/lib/api";
import type { SyncResult } from "./core";
import { applyResults, deviceId, pendingScans, setAdmitted } from "./store";

type SyncOut = Schemas["SyncOut"];
let running: Promise<number> | null = null;

/**
 * Send this phone's pending scans, 200 at a time, oldest first; the server answers each one.
 * Safe to repeat: a batch whose answer was lost is sent again and changes nothing on the server.
 * One sync at a time per phone. Returns how many scans were settled; throws when offline.
 */
export function syncNow(token: string | null): Promise<number> {
  running ??= (async () => {
    let settled = 0;
    try {
      const device = await deviceId();
      for (;;) {
        const batch = await pendingScans(200);
        if (batch.length === 0) return settled;
        const out = await call<SyncOut>("/checkins/sync", {
          token,
          timeoutMs: 20_000,
          body: {
            device,
            scans: batch.map(({ client_scan_id, show_id, ticket_id, scanned_at }) => ({ client_scan_id, show_id, ticket_id, scanned_at })),
          },
        });
        await applyResults(out.results as SyncResult[]);
        for (const s of out.shows) await setAdmitted(s.show_id, s.admitted);
        settled += out.results.length;
        if (out.results.length < batch.length) return settled; // never spin on an answer that settles nothing
      }
    } finally {
      running = null;
    }
  })();
  return running;
}
