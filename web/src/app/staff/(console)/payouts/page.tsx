import type { Metadata } from "next";
import { MarkPaid } from "@/components/staff/MarkPaid";
import { staffMe } from "@/components/staff/session";
import { Card, Empty, PageHead } from "@/components/staff/ui";
import { api } from "@/lib/api";
import { rupeesExact, when } from "@/lib/format";

export const metadata: Metadata = { title: "Payouts" };

const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });

/** T8 · Payouts (A4): what each cinema business is owed per closed week, and marking it paid. Ledger only. */
export default async function StaffPayoutsPage() {
  const [me, ledger] = await Promise.all([staffMe(), api("/staff/payouts", { auth: true })]);
  const demo = !!me?.is_demo;
  const due = ledger.rows.filter((r) => !r.paid_at);
  const paid = ledger.rows.filter((r) => r.paid_at);

  return (
    <>
      <PageHead
        title="Payouts"
        sub="Per business and closed week (Monday to Sunday, IST): what customers paid online, minus Frontrow's ₹30 a ticket, is owed to the cinema. Marking a week paid freezes its statement. No money moves from here."
      />
      <dl className="mb-6 grid gap-4 sm:grid-cols-2">
        <Card className="grid gap-1">
          <dt className="text-sm font-semibold text-ink-2">Owed to cinemas</dt>
          <dd className="m-0 font-cond text-[clamp(36px,5vw,52px)] leading-none font-extrabold tabular-nums">{rupeesExact(ledger.due_paise)}</dd>
          <dd className="m-0 text-sm text-muted-foreground">
            {ledger.due_weeks} {ledger.due_weeks === 1 ? "week" : "weeks"} not paid yet
          </dd>
        </Card>
      </dl>
      {ledger.rows.length === 0 ? (
        <Empty title="Nothing owed" body="No closed week has online sales yet." />
      ) : (
        <div className="grid gap-8">
          {[
            { title: "Due", rows: due },
            { title: "Paid", rows: paid },
          ].map(
            (group) =>
              group.rows.length > 0 && (
                <section key={group.title} aria-label={group.title} className="grid gap-3">
                  <h2 className="font-cond text-2xl font-bold uppercase">{group.title}</h2>
                  <ul className="grid list-none gap-2 p-0">
                    {group.rows.map((r) => {
                      const label = `${r.business}, week of ${day.format(new Date(r.week_start))}`;
                      return (
                        <li key={`${r.business_id}-${r.week_start}`}>
                          <Card className="grid gap-3 sm:grid-cols-[1fr_auto_auto] sm:items-center sm:gap-6">
                            <span className="grid gap-0.5">
                              <b className="text-ink">
                                {r.business}
                                {r.suspended && <span className="ml-2 text-xs font-semibold text-red-dark uppercase">Suspended</span>}
                              </b>
                              <span className="text-sm text-muted-foreground">
                                {day.format(new Date(r.week_start))} to {day.format(new Date(r.week_end))} · {r.tickets.toLocaleString("en-IN")} tickets online
                              </span>
                            </span>
                            <span className="text-sm text-ink-2 tabular-nums sm:text-right">
                              {rupeesExact(r.sales_paise)} - {rupeesExact(r.fee_paise)} fee
                              {r.lines.map((l) => (
                                <span key={l.label} className="block">
                                  {l.label}: - {rupeesExact(-l.paise)}
                                </span>
                              ))}
                              <b className="block font-cond text-xl text-ink">{rupeesExact(r.owed_paise)}</b>
                            </span>
                            {r.paid_at ? (
                              <span className="text-sm text-muted-foreground">Paid {when(r.paid_at)}</span>
                            ) : (
                              <MarkPaid businessId={r.business_id} weekStart={r.week_start} label={label} demo={demo} />
                            )}
                          </Card>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ),
          )}
        </div>
      )}
    </>
  );
}
