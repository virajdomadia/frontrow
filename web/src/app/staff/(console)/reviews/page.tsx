import type { Metadata } from "next";
import Link from "next/link";
import { Stars } from "@/components/reviews/Stars";
import { RemoveReview } from "@/components/staff/RemoveReview";
import { staffMe } from "@/components/staff/session";
import { Card, DemoNotice, Empty, PageHead, Tabs } from "@/components/staff/ui";
import { api } from "@/lib/api";
import { when } from "@/lib/format";

export const metadata: Metadata = { title: "Reviews" };

type Props = { searchParams: Promise<{ status?: string; q?: string }> };

/** T8 · Review moderation (A6): the latest reviews on movie pages; remove abusive ones with a reason. */
export default async function StaffReviewsPage({ searchParams }: Props) {
  const raw = await searchParams;
  const status = raw.status === "removed" ? "removed" : "live";
  const q = (raw.q ?? "").slice(0, 60);
  const [me, reviews] = await Promise.all([staffMe(), api("/staff/reviews", { auth: true, searchParams: { status, q } })]);
  const demo = !!me?.is_demo;

  return (
    <>
      <PageHead
        title="Reviews"
        sub="Only customers scanned in at the door can review. Remove abuse, spoilers or spam with a reason: the review leaves the movie page and its author sees why."
      />
      {demo && <DemoNotice />}
      <Tabs
        current={status}
        items={[
          { key: "live", href: "/staff/reviews", label: "On movie pages" },
          { key: "removed", href: "/staff/reviews?status=removed", label: "Removed" },
        ]}
      />
      <form action="/staff/reviews" className="mb-6 flex flex-wrap gap-2">
        {status === "removed" && <input type="hidden" name="status" value="removed" />}
        <label className="sr-only" htmlFor="review-q">
          Search reviews
        </label>
        <input
          id="review-q"
          name="q"
          defaultValue={q}
          placeholder="Words or film title"
          className="w-[min(320px,100%)] rounded-btn border border-input bg-paper px-3 py-1.5 text-sm text-ink"
        />
      </form>
      {reviews.length === 0 ? (
        <Empty title={status === "removed" ? "Nothing removed" : "No reviews"} body={q ? "Nothing matches that search." : "Reviews appear here as customers write them."} />
      ) : (
        <ul className="grid list-none gap-2 p-0">
          {reviews.map((r) => (
            <li key={r.id}>
              <Card className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-start">
                <div className="grid gap-1">
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <Link href={`/movies/${r.film_slug}`} className="font-semibold text-ink">
                      {r.film_title}
                    </Link>
                    <Stars rating={r.rating} />
                  </span>
                  <p className="text-[15px] text-ink-2">{r.body ?? <span className="text-ink-3">Rating only, no words.</span>}</p>
                  <span className="text-xs text-muted-foreground">
                    {r.author} · {r.email} · {when(r.created_at)}
                  </span>
                  {r.removed_reason && (
                    <span className="text-sm text-red-dark">
                      Removed{r.removed_at ? ` ${when(r.removed_at)}` : ""}: {r.removed_reason}
                    </span>
                  )}
                </div>
                {status === "live" && <RemoveReview id={r.id} demo={demo} />}
              </Card>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
