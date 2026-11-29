"use client";

import { useCountdown } from "@/components/seat-map/useCountdown";
import { Button } from "@/components/ui/button";
import type { WaitlistPlace } from "@/lib/types";

/** An open waitlist offer: the seats, the 10-minute clock, and Claim. Shared by the seat map and My tickets. */
export function Offer({
  place,
  busy,
  onClaim,
  onLapse,
  heading,
  offset = 0,
}: {
  place: WaitlistPlace;
  busy: boolean;
  onClaim: () => void;
  onLapse: () => void;
  heading?: string;
  /** Server minus client clock, ms (the seat map knows it), so Claim ends when the hold does. */
  offset?: number;
}) {
  const clock = useCountdown(place.offered_until, offset, { onZero: onLapse });
  return (
    <div role="status" className="grid gap-3 rounded-card border-2 border-red-dark/70 bg-paper px-4 py-3.5 text-ink sm:flex sm:items-center sm:justify-between">
      <div className="grid gap-0.5">
        <b className="font-cond text-xl leading-tight font-bold uppercase">{heading ?? "Seats came free for you"}</b>
        <span className="text-sm text-ink-2">
          {place.offered_seats.join(", ")} {place.offered_seats.length === 1 ? "is" : "are"} held for you alone. Claim{" "}
          {place.offered_seats.length === 1 ? "it" : "them"} before the clock runs out, or they go to the next person in line.
        </span>
      </div>
      <div className="flex items-center gap-3">
        <span aria-label={`${clock.text} left`} className="font-cond text-3xl font-bold tabular-nums text-red-dark">
          {clock.text}
        </span>
        <Button disabled={busy || !clock.active} onClick={onClaim}>
          {busy ? "Claiming…" : `Claim ${place.seats} ${place.seats === 1 ? "seat" : "seats"}`}
        </Button>
      </div>
    </div>
  );
}
