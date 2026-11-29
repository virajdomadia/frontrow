import { Fragment } from "react";
import { PageHead } from "@/components/owner/ui";
import { api } from "@/lib/api";
import { rupeesExact, when } from "@/lib/format";
import { cn } from "@/lib/utils";

export const metadata = { title: "Payouts" };

const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
const span = (a: string, b: string) => `${day.format(new Date(a))} to ${day.format(new Date(b))}`;

const STATUS = {
  in_progress: ["This week", "bg-ink/8 text-ink-2"],
  due: ["Due from Frontrow", "bg-amber/15 text-[#8a4a10]"],
  paid: ["Paid", "bg-mint/15 text-[#1f6e57]"],
  nothing: ["No online sales", "bg-ink/8 text-ink-3"],
  carried: ["Carried to next week", "bg-red-dark/10 text-red-dark"],
} as const;

/** O10 · Payouts (A4): the weekly statement, collected online minus Frontrow's fee, to the paisa. Ledger only. */
export default async function PayoutsPage() {
  const weeks = await api("/owner/payouts", { auth: true });
  const due = weeks.filter((w) => w.status === "due").reduce((a, w) => a + w.owed_paise, 0);
  return (
    <>
      <PageHead
        title="Payouts"
        sub="Weeks run Monday to Sunday by when the booking was paid. Frontrow collects online bookings and pays you what's left after its fee; counter cash is already yours. A refund made after a week was paid comes off the next statement. A ledger: no money moves on this demo."
      />
      {due > 0 && (
        <p role="status" className="mb-6 rounded-card border border-amber/40 bg-amber/10 px-4 py-3 text-ink">
          <b>{rupeesExact(due)}</b> is due from Frontrow for closed weeks.
        </p>
      )}
      <ol className="grid list-none gap-3 p-0">
        {weeks.map((w) => (
          <li key={w.week_start} className="fr-stub grid gap-3 p-5 text-ink sm:grid-cols-[1fr_auto] sm:items-center">
            <div className="grid gap-1">
              <span className="flex flex-wrap items-center gap-3">
                <b className="font-cond text-2xl font-bold uppercase">{span(w.week_start, w.week_end)}</b>
                <span className={cn("rounded-sm px-[7px] py-[3px] text-xs font-semibold tracking-[.06em] uppercase", STATUS[w.status][1])}>
                  {STATUS[w.status][0]}
                </span>
              </span>
              <span className="text-sm text-ink-2">
                {`${w.tickets.toLocaleString("en-IN")} tickets in ${w.orders.toLocaleString("en-IN")} online bookings${w.counter_paise ? `, plus ${rupeesExact(w.counter_paise)} cash at your counter` : ""}${w.paid_at ? `. Marked paid ${when(w.paid_at)}` : ""}`}
              </span>
            </div>
            <dl className="grid grid-cols-[auto_auto] gap-x-6 gap-y-0.5 text-sm tabular-nums">
              <dt className="text-ink-2">Collected online</dt>
              <dd className="m-0 text-right">{rupeesExact(w.sales_paise)}</dd>
              <dt className="text-ink-2">Frontrow fee</dt>
              <dd className="m-0 text-right">- {rupeesExact(w.fee_paise)}</dd>
              {w.lines.map((l) => (
                <Fragment key={l.label}>
                  <dt className="text-ink-2">{l.label}</dt>
                  <dd className="m-0 text-right">- {rupeesExact(-l.paise)}</dd>
                </Fragment>
              ))}
              <dt className="border-t border-ink/20 pt-1 font-semibold">{w.status === "paid" ? "Paid to you" : w.owed_paise < 0 ? "Short this week" : "Owed to you"}</dt>
              <dd className="m-0 border-t border-ink/20 pt-1 text-right font-cond text-xl font-bold">
                {w.owed_paise < 0 ? `- ${rupeesExact(-w.owed_paise)}` : rupeesExact(w.owed_paise)}
              </dd>
            </dl>
          </li>
        ))}
      </ol>
    </>
  );
}
