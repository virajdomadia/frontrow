/**
 * The booking flow's pure parts (no React Native), tested with node:test: the seat map's pinch
 * and pan on top of the web's own camera maths (`web/src/components/seat-map/viewbox.ts`), how
 * the phone pays, and the QR drawn as runs of dark modules.
 */
import { clamp, panBy, zoomAt, type Size } from "../../../web/src/components/seat-map/viewbox.ts";
import type { Box } from "../../../web/src/components/seat-map/core.ts";

export type Touch = { x: number; y: number };

const mid = (t: Touch[]): Touch => ({ x: (t[0].x + t[1].x) / 2, y: (t[0].y + t[1].y) / 2 });
const gap = (t: Touch[]) => Math.hypot(t[0].x - t[1].x, t[0].y - t[1].y);

/**
 * The camera after a gesture: one finger pans, two fingers zoom about their midpoint and pan with
 * it. `start` is the box and touches when the gesture (or its finger count) began.
 */
export function gesture(start: { box: Box; touches: Touch[] }, now: Touch[], view: Size, content: Box): Box {
  let box = start.box;
  if (now.length >= 2 && start.touches.length >= 2) {
    const a = mid(start.touches);
    const b = mid(now);
    box = zoomAt(box, view, gap(now) / Math.max(gap(start.touches), 1), a.x, a.y);
    box = panBy(box, view, b.x - a.x, b.y - a.y);
  } else if (now.length >= 1 && start.touches.length >= 1) {
    box = panBy(box, view, now[0].x - start.touches[0].x, now[0].y - start.touches[0].y);
  }
  return clamp(box, content, view);
}

/** A touch that barely moved is a tap on a seat, not a drag. */
export const isTap = (dx: number, dy: number, ms: number) => Math.hypot(dx, dy) < 8 && ms < 500;

export type PayMode = "demo" | "native" | "web" | "browser";

/**
 * How this phone pays an order. Demo gateway: a test button. Razorpay: the native SDK in the APK
 * or dev build; checkout.js in the browser build; Expo Go has no Razorpay SDK, so it hands off
 * to the website's checkout page and comes back with the payment.
 */
export function payMode(gateway: string, platform: string, hasNativeSdk: boolean): PayMode {
  if (gateway !== "razorpay") return "demo";
  if (platform === "web") return "web";
  return hasNativeSdk ? "native" : "browser";
}

/** The QR's dark modules as horizontal runs per row: far fewer views than one per module. */
export function qrRuns(size: number, dark: (x: number, y: number) => boolean): { y: number; x: number; w: number }[] {
  const runs: { y: number; x: number; w: number }[] = [];
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if (!dark(x, y)) continue;
      const start = x;
      while (x + 1 < size && dark(x + 1, y)) x++;
      runs.push({ y, x: start, w: x - start + 1 });
    }
  }
  return runs;
}

/**
 * When to say "2 minutes left on your hold", on the phone's clock (`offset` = server - device,
 * from the seat snapshot). Null when that moment has passed: no reminder rather than a late one.
 */
export function reminderAt(expiresAt: string, now: number, offset = 0): Date | null {
  const at = Date.parse(expiresAt) - offset - 120_000;
  return Number.isFinite(at) && at > now ? new Date(at) : null;
}

export type Till = { key: string; seats: string } | null;

/**
 * The counter sale's idempotency key: the same seats retried after a lost answer send the same
 * key (so the api returns the first sale, never a second one); different seats get a new key.
 */
export function tillKey(prev: Till, picked: string[], fresh: () => string): { key: string; seats: string } {
  const seats = [...picked].sort().join();
  return prev?.seats === seats ? prev : { key: fresh(), seats };
}

export type PayClock = { phase: "held" | "lapsed" | "closed"; left: number };

/**
 * What the pay screen counts down. While the seat hold lives: the hold (10 minutes), never the
 * longer pay window (15). After it lapses the order can still be paid until `pay_by`, but the
 * seats are no longer promised. Unknown hold: no promise either.
 */
export function payClock(order: { status: string; hold_expires_at?: string | null; pay_by: string }, now: number): PayClock {
  const payLeft = Date.parse(order.pay_by) - now;
  if (order.status !== "pending" || !(payLeft > 0)) return { phase: "closed", left: 0 };
  const holdLeft = order.hold_expires_at ? Date.parse(order.hold_expires_at) - now : 0;
  return holdLeft > 0 ? { phase: "held", left: Math.min(holdLeft, payLeft) } : { phase: "lapsed", left: payLeft };
}
