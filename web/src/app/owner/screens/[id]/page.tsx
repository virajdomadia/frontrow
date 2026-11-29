import Link from "next/link";
import { notFound } from "next/navigation";
import { TEMPLATE_LABEL } from "@/components/owner/format";
import { LayoutPreview } from "@/components/owner/LayoutPreview";
import { SeatHeatmap } from "@/components/owner/SeatHeatmap";
import { PageHead, Stat } from "@/components/owner/ui";
import { buttonVariants } from "@/components/ui/button";
import { api, ApiRequestError } from "@/lib/api";

export const metadata = { title: "Screen" };

type Props = { params: Promise<{ id: string }> };

/** O4 · one screen's seat map, read-only (seats are generated once). */
export default async function ScreenPage({ params }: Props) {
  const { id } = await params;
  let screen;
  try {
    screen = await api("/owner/screens/{screen_id}", { params: { screen_id: id }, auth: true });
  } catch (e) {
    if (e instanceof ApiRequestError && e.status === 404) notFound();
    throw e;
  }
  const heat = await api("/owner/screens/{screen_id}/heatmap", { params: { screen_id: id }, auth: true });
  return (
    <>
      <PageHead
        title={screen.name}
        sub={`${TEMPLATE_LABEL[screen.template]} · ${screen.formats.join(" / ")}`}
        back={{ href: `/owner/cinemas/${screen.cinema_id}`, label: "Cinema" }}
        action={
          <Link href={`/owner/shows/new?screen=${screen.id}`} className={buttonVariants()}>
            Schedule shows here
          </Link>
        }
      />
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Seats" value={screen.seat_count} />
        <Stat label="Tiers" value={screen.tiers.length} hint={screen.tiers.map((t) => t.label).join(" · ")} />
        <Stat label="Formats" value={screen.formats.length} hint={screen.formats.join(" · ")} />
        <Stat label="Upcoming shows" value={screen.upcoming_shows} />
      </div>
      <LayoutPreview layout={screen.layout} />
      <section aria-labelledby="heat" className="mt-10 grid gap-3">
        <div>
          <h2 id="heat" className="font-cond text-3xl font-extrabold uppercase">
            Which seats sell first
          </h2>
          <p className="max-w-[65ch] text-sm text-muted-foreground">
            {heat.shows
              ? `Across the ${heat.shows} shows that played here in the last ${heat.days} days: the darker a seat, the sooner it's usually booked.`
              : `Fills in once shows have played here (the last ${heat.days} days count).`}
          </p>
        </div>
        {heat.shows > 0 && <SeatHeatmap layout={screen.layout} seats={heat.seats} shows={heat.shows} />}
      </section>
    </>
  );
}
