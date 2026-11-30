/**
 * The offline wallet's pure part: which saved tickets to keep and show, and the calendar entry
 * (the website's own googleCalendarUrl). Storage is `store.ts`; node:test runs this file.
 */
import { googleCalendarUrl } from "../../../web/src/lib/calendar.ts";

/** What the wallet keeps per order: the `GET /tickets/{order}` answer, as it was. */
export type Saved = {
  order: {
    id: string;
    seats: { label: string }[];
    show: { starts_at: string; ends_at: string; film: { title: string }; cinema: { name: string; address: string }; screen_name: string };
  };
  tickets: { id: string; label: string; qr_token: string }[];
};

const KEEP_MS = 2 * 86400_000; // a show's tickets stay two days after it ends, then go

/** Upcoming first (soonest at the top), then shows that ended in the last two days; older ones go. */
export function walletList<T extends Saved>(saved: T[], now: Date): { upcoming: T[]; recent: T[]; drop: string[] } {
  const t = now.getTime();
  const ends = (x: T) => Date.parse(x.order.show.ends_at);
  const byStart = (a: T, b: T) => Date.parse(a.order.show.starts_at) - Date.parse(b.order.show.starts_at);
  return {
    upcoming: saved.filter((x) => ends(x) >= t).sort(byStart),
    recent: saved.filter((x) => ends(x) < t && ends(x) >= t - KEEP_MS).sort(byStart).reverse(),
    drop: saved.filter((x) => ends(x) < t - KEEP_MS).map((x) => x.order.id),
  };
}

/** "Add to calendar": a Google Calendar template link (opens the Calendar app on Android). */
export function calendarLink(b: Saved, webUrl: string): string {
  const { show } = b.order;
  return googleCalendarUrl({
    uid: b.order.id,
    title: show.film.title,
    start: show.starts_at,
    end: show.ends_at,
    location: `${show.cinema.name}, ${show.cinema.address}`,
    description: `Frontrow tickets, seats ${b.order.seats.map((s) => s.label).join(", ")}`,
    url: `${webUrl}/tickets/${b.order.id}`,
  });
}
