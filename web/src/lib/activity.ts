/**
 * Timed polls (waitlist, today's board, a payment confirming) ask `pollWanted()` before each
 * request: only a visible tab someone has touched in the last IDLE_MS polls. An unattended open
 * tab otherwise wakes the API every few seconds all day, and each wake is billed CPU. The next
 * tick after the person comes back polls as usual. The seat map's stream has its own copy of
 * this rule (useSeatState), since it closes a connection rather than skipping a tick.
 */
export const IDLE_MS = 10 * 60_000;
const ACTIVITY = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart", "focus"] as const;

let lastActive = Date.now(); // the page just loaded: someone opened it

// Installed once, when the first client component that polls is loaded in the browser.
if (typeof window !== "undefined") {
  const mark = () => {
    lastActive = Date.now();
  };
  for (const e of ACTIVITY) window.addEventListener(e, mark, { passive: true });
}

/** Pure rule, for tests: visible and touched within IDLE_MS. */
export function wanted(visible: boolean, lastActiveAt: number, now: number): boolean {
  return visible && now - lastActiveAt <= IDLE_MS;
}

export function pollWanted(): boolean {
  return wanted(document.visibilityState === "visible", lastActive, Date.now());
}
