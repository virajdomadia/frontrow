"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { pollWanted } from "@/lib/activity";
import { ApiRequestError } from "@/lib/api-error";
import { messageOf, send } from "@/lib/client";
import type { Cert, Claimed, ShowWaitlist } from "@/lib/types";
import { Offer } from "./Offer";

const POLL_MS = 15_000; // a read also makes the offer when seats came free (no cron on the api)

/**
 * C13 · The waitlist on a sold-out seat map: join for N seats, your place in line, and an offer
 * to claim with its countdown. Renders nothing while the show has seats to pick. On a full hall
 * the "How many seats?" dialog never opens, so the seat count and an A film's 18+ tick live here.
 */
export function WaitlistPanel({
  showId,
  seats: initialSeats,
  cert,
  offset,
  onOffer,
  onClaimed,
}: {
  showId: string;
  seats: number;
  cert: Cert | null | undefined;
  offset: number;
  /** The seat ids on offer to this customer (none when there's no offer). */
  onOffer: (ids: string[]) => void;
  onClaimed: (c: Claimed) => void;
}) {
  const [state, setState] = useState<ShowWaitlist | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [signIn, setSignIn] = useState(false);
  const [seats, setSeats] = useState(initialSeats);
  const [adult, setAdult] = useState(cert !== "A");

  const load = useCallback(async () => {
    try {
      setState(await send<ShowWaitlist>("GET", `/shows/${showId}/waitlist`));
    } catch {
      // Keep what we have; the next tick tries again.
    }
  }, [showId]);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => pollWanted() && void load(), POLL_MS);
    return () => window.clearInterval(t);
  }, [load]);

  const mine = state?.mine;
  const offerIds = mine?.status === "offered" ? mine.offered_seat_ids : [];
  const offerKey = offerIds.join();
  useEffect(() => onOffer(offerKey ? offerKey.split(",") : []), [offerKey, onOffer]);

  async function act(job: () => Promise<void>) {
    setBusy(true);
    setNote("");
    try {
      await job();
    } catch (e) {
      if (e instanceof ApiRequestError && e.status === 401) setSignIn(true);
      else setNote(messageOf(e));
      void load();
    } finally {
      setBusy(false);
    }
  }

  if (!state || (!mine && !state.can_join)) return null;

  const ageTick = cert === "A" && (
    <label className="flex w-full cursor-pointer items-center gap-2 text-sm font-semibold">
      <input type="checkbox" checked={adult} onChange={(e) => setAdult(e.target.checked)} className="size-4 accent-[#B8232F]" />
      Everyone in my booking is 18 or older (rated A, ID may be checked)
    </label>
  );

  if (mine?.status === "offered")
    return (
      <div className="mt-3 grid gap-2">
        <Offer
          place={mine}
          offset={offset}
          busy={busy}
          blocked={!adult}
          onLapse={() => void load()}
          onClaim={() =>
            act(async () => {
              const claimed = await send<Claimed>("POST", `/waitlist/${mine.id}/claim`);
              onClaimed(claimed);
              setState({ ...state, mine: null, can_join: false }); // holding seats now: book them
            })
          }
        />
        {ageTick}
        {note && <p className="text-sm text-red-dark">{note}</p>}
      </div>
    );

  return (
    <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-card border border-ink/15 bg-paper px-4 py-3 text-sm text-ink">
      {mine ? (
        <>
          <span>
            <b className="font-semibold">You&apos;re #{mine.position} in line</b>{" "}
            <span className="text-ink-2">
              for {mine.seats} {mine.seats === 1 ? "seat" : "seats"}. When seats free up they&apos;re held for you; your 10 minutes start when you open the offer, here or on My tickets.
            </span>
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              act(async () => {
                await send("DELETE", `/waitlist/${mine.id}`);
                setState({ ...state, mine: null, waiting: Math.max(0, state.waiting - 1) });
              })
            }
            className="cursor-pointer text-sm text-ink-2 underline underline-offset-4 hover:text-ink"
          >
            Leave the line
          </button>
        </>
      ) : (
        <>
          <span>
            <b className="font-semibold">Join the waitlist.</b>{" "}
            <span className="text-ink-2">
              {state.waiting ? `${state.waiting} ${state.waiting === 1 ? "person is" : "people are"} waiting. ` : ""}
              If {seats === 1 ? "a seat frees" : `${seats} seats free`} up, the first in line gets them held.
            </span>
          </span>
          {signIn ? (
            <Link href={`/sign-in?next=${encodeURIComponent(`/book/${showId}`)}`} className="font-semibold text-red-dark underline underline-offset-4">
              Sign in to join
            </Link>
          ) : (
            <span className="flex items-center gap-2">
              <label className="flex items-center gap-1.5 text-ink-2">
                Seats
                <select
                  value={seats}
                  onChange={(e) => setSeats(Number(e.target.value))}
                  className="h-9 cursor-pointer rounded-btn border border-ink/25 bg-paper px-2 font-semibold text-ink"
                >
                  {Array.from({ length: 10 }, (_, i) => i + 1).map((k) => (
                    <option key={k} value={k}>
                      {k}
                    </option>
                  ))}
                </select>
              </label>
              <Button
                size="sm"
                disabled={busy || !adult}
                onClick={() => act(async () => setState({ ...state, mine: await send("POST", `/shows/${showId}/waitlist`, { seats }) }))}
              >
                Wait for {seats} {seats === 1 ? "seat" : "seats"}
              </Button>
            </span>
          )}
          {!signIn && ageTick}
        </>
      )}
      {note && <p className="w-full text-sm text-red-dark">{note}</p>}
    </div>
  );
}
