import type { FilmDetail } from "@/lib/types";
import { Stars } from "./Stars";

const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" });

/** C2 rating block: the share who liked it, the average, the latest reviews. Only scanned-in viewers can write one. */
export function FilmReviews({ reviews }: { reviews: FilmDetail["reviews"] }) {
  const { rating } = reviews;
  return (
    <section aria-labelledby="reviews" className="mx-auto grid w-[min(1240px,100%-32px)] gap-5 pb-10">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
        <h2 id="reviews" className="font-cond text-3xl font-extrabold uppercase">
          Audience reviews
        </h2>
        {rating && (
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-2">
            <b className="font-cond text-4xl leading-none text-red-dark">{rating.liked_pct}%</b>
            <span>liked it</span>
            <span className="flex items-center gap-1.5">
              <Stars rating={rating.average} /> {rating.average.toFixed(1)} from {rating.count} {rating.count === 1 ? "rating" : "ratings"}
            </span>
          </p>
        )}
      </div>
      {reviews.reviews.length ? (
        <ul className="grid list-none gap-3 p-0 md:grid-cols-2 lg:grid-cols-3">
          {reviews.reviews.map((r) => (
            <li key={r.id} className="grid content-start gap-2 rounded-card bg-plum-2 p-4">
              <span className="flex items-center justify-between gap-3 text-sm">
                <b className="font-semibold">{r.author}</b>
                <Stars rating={r.rating} />
              </span>
              <p className="text-[15px] leading-relaxed text-ink-2">{r.body ?? <span className="text-ink-3 italic">(no text)</span>}</p>
              <span className="text-xs text-ink-3">Scanned in at the door, reviewed {day.format(new Date(r.created_at))}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="max-w-[65ch] text-muted-foreground">
          No reviews yet. Only people whose ticket was scanned in at the door can review, so every rating here comes from someone who watched it.
        </p>
      )}
    </section>
  );
}
