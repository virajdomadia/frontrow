"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { pollWanted } from "@/lib/activity";
import { messageOf, send } from "@/lib/client";
import { when } from "@/lib/format";
import type { WaitlistPlace } from "@/lib/types";
import { Offer } from "./Offer";

const POLL_MS = 20_000;

/**
 * C11 + C13 · My tickets: an offer from a waitlist shows here first, with its clock (the email is
 * a copy, and is off on this demo site); then the shows the customer is in line for.
 */
export function MyWaitlist({ initial }: { initial: WaitlistPlace[] }) {
  const router = useRouter();
  const [places, setPlaces] = useState(initial);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    try {
      setPlaces(await send<WaitlistPlace[]>("GET", "/my/waitlist"));
    } catch {
      // Keep what we have.
    }
  }, []);

  useEffect(() => {
    const t = window.setInterval(() => pollWanted() && void load(), POLL_MS);
    return () => window.clearInterval(t);
  }, [load]);

  async function claim(place: WaitlistPlace) {
    setBusy(place.id);
    setNote("");
    try {
      await send("POST", `/waitlist/${place.id}/claim`);
      router.push(`/book/${place.show.id}`);
    } catch (e) {
      setNote(messageOf(e));
      setBusy("");
      void load();
    }
  }

  if (!places.length) return null;
  const offers = places.filter((p) => p.status === "offered");
  const waiting = places.filter((p) => p.status === "waiting");
  const cancelled = places.filter((p) => p.status === "cancelled");
  return (
    <section aria-labelledby="waitlist" className="grid gap-3">
      <h2 id="waitlist" className="font-cond text-3xl font-bold uppercase">
        Waitlist <span className="text-faint">· {places.length}</span>
      </h2>
      {offers.map((p) => (
        <Offer
          key={p.id}
          place={p}
          busy={busy === p.id}
          heading={`${p.show.film.title}, ${when(p.show.starts_at)}: seats for you`}
          onClaim={() => void claim(p)}
          onLapse={() => void load()}
        />
      ))}
      {cancelled.map((p) => (
        <p key={p.id} role="status" className="rounded-card border border-amber/40 bg-amber/10 px-4 py-3 text-sm text-ink">
          <b className="font-semibold">
            {p.show.film.title}, {when(p.show.starts_at)} was cancelled by {p.show.cinema.name}.
          </b>{" "}
          <span className="text-ink-2">The waitlist for it has closed and you weren&apos;t charged. </span>
          <Link href={`/movies/${p.show.film.slug}/shows`} className="font-semibold text-red-dark underline underline-offset-4">
            Other showtimes
          </Link>
        </p>
      ))}
      {note && (
        <p role="alert" className="text-sm text-red-dark">
          {note}
        </p>
      )}
      {waiting.length > 0 && (
        <ul className="grid list-none gap-2 p-0 md:grid-cols-2">
          {waiting.map((p) => (
            <li key={p.id}>
              <Link
                href={`/book/${p.show.id}`}
                className="grid gap-0.5 rounded-card bg-plum-2 px-4 py-3 text-ink no-underline transition-colors hover:bg-plum-3"
              >
                <b className="font-cond text-xl leading-tight font-bold uppercase">{p.show.film.title}</b>
                <span className="text-sm text-ink-2">
                  {when(p.show.starts_at)} · {p.show.cinema.name}
                </span>
                <span className="text-sm font-semibold text-red-dark">
                  #{p.position} in line for {p.seats} {p.seats === 1 ? "seat" : "seats"}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
