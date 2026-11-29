"use client";

import { Star } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { messageOf, send } from "@/lib/client";
import { refreshFilm } from "@/lib/revalidate";
import type { TicketBundle } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Stars } from "./Stars";

const WORDS = ["", "Didn't like it", "It was okay", "Good", "Really good", "Loved it"];

/** C12 · Review on the ticket page: open once a ticket on this order was scanned in, one per film. */
export function ReviewBox({ slug, title, review, past }: { slug: string; title: string; review: TicketBundle["review"]; past: boolean }) {
  const router = useRouter();
  const [rating, setRating] = useState(0);
  const [hover, setHover] = useState(0);
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!review) return null;

  if (review.mine) {
    return (
      <section aria-labelledby="your-review" className="no-print grid gap-2 rounded-card bg-plum-2 p-5 sm:max-w-[560px]">
        <h2 id="your-review" className="font-cond text-2xl font-bold uppercase">
          Your review
        </h2>
        <Stars rating={review.mine.rating} />
        {review.mine.body && <p className="text-[15px] text-ink-2">{review.mine.body}</p>}
        {review.removed_reason && (
          <p role="note" className="text-sm text-red-dark">
            Frontrow staff took this review off the movie page: {review.removed_reason}
          </p>
        )}
      </section>
    );
  }
  if (!review.can_review) {
    return past ? null : (
      <p className="no-print text-sm text-muted-foreground">After the show, once your ticket is scanned in at the door, you can rate {title} here.</p>
    );
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!rating) return setError("Pick a star rating first.");
    setBusy(true);
    setError("");
    try {
      await send("POST", `/films/${slug}/reviews`, { rating, body: body.trim() || null });
      await refreshFilm(slug);
      router.refresh();
    } catch (err) {
      setError(messageOf(err, "Couldn't save your review. Try again."));
      setBusy(false);
    }
  }

  const shown = hover || rating;
  return (
    <form onSubmit={submit} aria-labelledby="rate" className="no-print grid gap-3 rounded-card border border-border bg-paper p-5 text-ink sm:max-w-[560px]">
      <h2 id="rate" className="font-cond text-2xl font-bold uppercase">
        How was {title}?
      </h2>
      <fieldset className="grid gap-1">
        <legend className="text-sm text-ink-2">You were scanned in, so your rating counts.</legend>
        <div className="flex items-center gap-1" onMouseLeave={() => setHover(0)}>
          {[1, 2, 3, 4, 5].map((n) => (
            <label key={n} className="cursor-pointer rounded-btn p-0.5 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ink" onMouseEnter={() => setHover(n)}>
              <input type="radio" name="rating" value={n} checked={rating === n} onChange={() => setRating(n)} className="sr-only" />
              <Star aria-hidden="true" className={cn("size-8 text-red-dark transition-transform active:scale-95", n <= shown ? "fill-current" : "fill-transparent")} />
              <span className="sr-only">{`${n} ${n === 1 ? "star" : "stars"}: ${WORDS[n]}`}</span>
            </label>
          ))}
          <span aria-hidden="true" className="ml-2 text-sm font-semibold text-ink-2">
            {WORDS[shown]}
          </span>
        </div>
      </fieldset>
      <label className="grid gap-1.5 text-sm text-ink-2">
        A few words (optional)
        <textarea
          value={body}
          onChange={(e) => setBody(e.target.value)}
          maxLength={1000}
          rows={3}
          className="rounded-btn border border-input bg-paper px-3 py-2 text-[15px] text-ink"
        />
      </label>
      {error && (
        <p role="alert" className="text-sm text-red-dark">
          {error}
        </p>
      )}
      <Button type="submit" disabled={busy} className="w-fit">
        {busy ? "Saving…" : "Post review"}
      </Button>
    </form>
  );
}
