"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api-error";
import { messageOf, send } from "@/lib/client";
import type { Claimed, ShowWaitlist } from "@/lib/types";
import { Offer } from "./Offer";

const POLL_MS = 15_000; // a read also makes the offer when seats came free (no cron on the api)

/**
 * C13 · The waitlist on a sold-out seat map: join for N seats, your place in line, and an offer
 * to claim with its countdown. Renders nothing while the show has seats to pick.
 */
export function WaitlistPanel({
  showId,
  seats,
  offset,
  onClaimed,
}: {
  showId: string;
  seats: number;
  offset: number;
  onClaimed: (c: Claimed) => void;
}) {
  const [state, setState] = useState<ShowWaitlist | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [signIn, setSignIn] = useState(false);

  const load = useCallback(async () => {
    try {
      setState(await send<ShowWaitlist>("GET", `/shows/${showId}/waitlist`));
    } catch {
      // Keep what we have; the next tick tries again.
    }
  }, [showId]);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => document.visibilityState === "visible" && void load(), POLL_MS);
    return () => window.clearInterval(t);
  }, [load]);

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

  const mine = state?.mine;
  if (!state || (!mine && !state.can_join)) return null;

  if (mine?.status === "offered")
    return (
      <div className="mt-3 grid gap-1">
        <Offer
          place={mine}
          offset={offset}
          busy={busy}
          onLapse={() => void load()}
          onClaim={() =>
            act(async () => {
              const claimed = await send<Claimed>("POST", `/waitlist/${mine.id}/claim`);
              onClaimed(claimed);
              setState({ ...state, mine: null, can_join: false }); // holding seats now: book them
            })
          }
        />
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
              for {mine.seats} {mine.seats === 1 ? "seat" : "seats"}. When seats free up they&apos;re held for you for 10 minutes; we&apos;ll show it here and on My tickets.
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
              If {seats === 1 ? "a seat frees" : `${seats} seats free`} up, the first in line gets them held for 10 minutes.
            </span>
          </span>
          {signIn ? (
            <Link href={`/sign-in?next=${encodeURIComponent(`/book/${showId}`)}`} className="font-semibold text-red-dark underline underline-offset-4">
              Sign in to join
            </Link>
          ) : (
            <Button
              size="sm"
              disabled={busy}
              onClick={() => act(async () => setState({ ...state, mine: await send("POST", `/shows/${showId}/waitlist`, { seats }) }))}
            >
              Wait for {seats} {seats === 1 ? "seat" : "seats"}
            </Button>
          )}
        </>
      )}
      {note && <p className="w-full text-sm text-red-dark">{note}</p>}
    </div>
  );
}
