import Link from "next/link";
import { PageHead, Stat } from "@/components/owner/ui";
import { Tabs } from "@/components/staff/ui";
import { Button, buttonVariants } from "@/components/ui/button";
import { api, ApiRequestError } from "@/lib/api";
import { rupees } from "@/lib/format";

export const metadata = { title: "Sales reports" };

const BY = ["day", "film", "show"] as const;
type By = (typeof BY)[number];
const LABEL: Record<By, string> = { day: "By day", film: "By film", show: "By show" };
const HEAD: Record<By, string> = { day: "Day", film: "Film", show: "Show" };

type Props = { searchParams: Promise<{ by?: string; from?: string; to?: string }> };
const dayFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const narrow = "hidden px-4 py-2.5 text-right tabular-nums sm:table-cell"; // bookings and tickets: off on a phone
const isDay = (v?: string) => (v && /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : undefined);

/** O10 · Sales reports (A3): paid ticket sales by day, film or show, online and counter, with CSV. */
export default async function ReportsPage({ searchParams }: Props) {
  const q = await searchParams;
  const by: By = BY.includes(q.by as By) ? (q.by as By) : "day";
  const range = { from: isDay(q.from), to: isDay(q.to) };
  let data;
  let error = "";
  try {
    data = await api("/owner/reports", { auth: true, searchParams: { by, ...range } });
  } catch (e) {
    if (!(e instanceof ApiRequestError) || e.status !== 422) throw e;
    error = e.body.message; // no numbers under it: they wouldn't match the dates in the boxes
  }
  const from = data?.start ?? range.from ?? "";
  const to = data?.end ?? range.to ?? "";
  const qs = (over: Record<string, string>) => new URLSearchParams({ by, from, to, ...over }).toString();

  return (
    <>
      <PageHead
        title="Sales reports"
        sub="Paid tickets by the day they were bought, before Frontrow's fee; refunds are left out. Counter sales are the cash part."
        action={
          data && (
            <a href={`/api/owner/reports?${qs({ format: "csv" })}`} download className={buttonVariants({ variant: "outline" })}>
              Download CSV
            </a>
          )
        }
      />
      <form className="mb-4 flex flex-wrap items-end gap-3 text-sm" action="/owner/reports">
        <input type="hidden" name="by" value={by} />
        <label className="grid gap-1 text-ink-2">
          From
          <input type="date" name="from" defaultValue={from} className="rounded-btn border border-input bg-paper px-2 py-1.5 text-ink" />
        </label>
        <label className="grid gap-1 text-ink-2">
          To
          <input type="date" name="to" defaultValue={to} className="rounded-btn border border-input bg-paper px-2 py-1.5 text-ink" />
        </label>
        <Button type="submit" variant="paper" size="sm">
          Show
        </Button>
        {error && (
          <p role="alert" className="text-red-dark">
            {error}
          </p>
        )}
      </form>
      {data && (
        <>
          <Tabs current={by} items={BY.map((b) => ({ key: b, href: `/owner/reports?${qs({ by: b })}`, label: LABEL[b] }))} />
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Ticket sales" value={rupees(data.sales_paise)} hint={`${dayFmt.format(new Date(data.start))} to ${dayFmt.format(new Date(data.end))}`} />
            <Stat label="Tickets" value={data.tickets.toLocaleString("en-IN")} hint={`${data.orders.toLocaleString("en-IN")} bookings`} />
            <Stat label="At the counter" value={rupees(data.counter_paise)} hint="Cash, already yours" />
            <Stat label="Frontrow fee" value={rupees(data.fee_paise)} hint="Paid by customers online, on top" />
          </div>
          {data.rows.length === 0 ? (
            <p className="rounded-card border border-dashed border-ink/25 px-6 py-8 text-muted-foreground">
              No paid sales in this range. Try a longer one, or see <Link href="/owner/today" className="underline underline-offset-4">Today</Link>.
            </p>
          ) : (
            <div role="region" aria-label={`Sales ${LABEL[by].toLowerCase()}`} tabIndex={0} className="overflow-x-auto rounded-card border border-border bg-paper">
              <table className="w-full text-sm sm:min-w-[640px]">
                <thead className="text-left text-xs tracking-[.08em] text-ink-3 uppercase">
                  <tr className="border-b border-border">
                    <th className="px-4 py-2.5 font-semibold">{HEAD[by]}</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Sales</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Of which counter</th>
                    <th className="hidden px-4 py-2.5 text-right font-semibold sm:table-cell">Bookings</th>
                    <th className="hidden px-4 py-2.5 text-right font-semibold sm:table-cell">Tickets</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((r) => (
                    <tr key={r.key} className="border-b border-border/60 last:border-0">
                      <td className="px-4 py-2.5 text-ink">
                        {r.label}
                        <span className="block text-xs text-ink-3 sm:hidden">{r.tickets.toLocaleString("en-IN")} tickets</span>
                      </td>
                      <td className="px-4 py-2.5 text-right font-semibold tabular-nums">{rupees(r.sales_paise)}</td>
                      <td className="px-4 py-2.5 text-right tabular-nums text-ink-2">{r.counter_paise ? rupees(r.counter_paise) : "-"}</td>
                      <td className={narrow}>{r.orders.toLocaleString("en-IN")}</td>
                      <td className={narrow}>{r.tickets.toLocaleString("en-IN")}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t-2 border-ink/20 font-semibold">
                    <td className="px-4 py-2.5">Total</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{rupees(data.sales_paise)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{rupees(data.counter_paise)}</td>
                    <td className={narrow}>{data.orders.toLocaleString("en-IN")}</td>
                    <td className={narrow}>{data.tickets.toLocaleString("en-IN")}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
