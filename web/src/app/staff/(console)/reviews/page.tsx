import type { Metadata } from "next";
import Link from "next/link";
import { Stars } from "@/components/reviews/Stars";
import { RemoveReview } from "@/components/staff/RemoveReview";
import { staffMe } from "@/components/staff/session";
import { Card, Empty, PageHead, Tabs } from "@/components/staff/ui";
import { api } from "@/lib/api";
import { when } from "@/lib/format";

export const metadata: Metadata = { title: "Reviews" };

type Props = { searchParams: Promise<{ status?: string; q?: string; page?: string }> };
const PAGE = 20; // the api's page size

/** T8 · Review moderation (A6): the latest reviews on movie pages; remove abusive ones with a reason. */
export default async function StaffReviewsPage({ searchParams }: Props) {
  const raw = await searchParams;
  const status = raw.status === "removed" ? "removed" : "live";
  const q = (raw.q ?? "").slice(0, 60);
  const page = Math.min(Math.max(1, Number.parseInt(raw.page ?? "1", 10) || 1), 500);
  const offset = String((page - 1) * PAGE);
  const [me, reviews] = await Promise.all([staffMe(), api("/staff/reviews", { auth: true, searchParams: { status, q, offset } })]);
  const pageHref = (n: number) => `/staff/reviews?${new URLSearchParams({ ...(status === "removed" ? { status } : {}), ...(q ? { q } : {}), page: String(n) })}`;
  const demo = !!me?.is_demo;

  return (
    <>
      <PageHead
        title="Reviews"
        sub="Only customers scanned in at the door can review. Remove abuse, spoilers or spam with a reason: the review leaves the movie page and its author sees why."
      />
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
          placeholder="Words, film or author"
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
                  <p className="text-[15px] text-ink-2">{r.body ?? (
                      <span className="text-ink-3 italic">{demo && r.removed_at ? "(words hidden on the demo account)" : "(no text)"}</span>
                    )}</p>
                  <span className="text-xs text-muted-foreground">
                    {r.author} · {r.email} · {when(r.created_at)}
                  </span>
                  {r.removed_at && (
                    <span className="text-sm text-red-dark">
                      Removed {when(r.removed_at)}
                      {r.removed_reason ? `: ${r.removed_reason}` : ""}
                    </span>
                  )}
                </div>
                {status === "live" && <RemoveReview id={r.id} slug={r.film_slug} demo={demo} />}
              </Card>
            </li>
          ))}
        </ul>
      )}
      {(page > 1 || reviews.length === PAGE) && (
        <nav aria-label="Pages" className="mt-6 flex items-center justify-between text-sm font-semibold">
          {page > 1 ? (
            <Link href={pageHref(page - 1)} className="text-red-dark underline underline-offset-4">
              Newer
            </Link>
          ) : (
            <span />
          )}
          <span className="text-ink-3">Page {page}</span>
          {reviews.length === PAGE ? (
            <Link href={pageHref(page + 1)} className="text-red-dark underline underline-offset-4">
              Older
            </Link>
          ) : (
            <span />
          )}
        </nav>
      )}
    </>
  );
}
