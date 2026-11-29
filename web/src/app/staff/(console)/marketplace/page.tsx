import type { Metadata } from "next";
import { Card, Empty, PageHead, Tabs } from "@/components/staff/ui";
import { api } from "@/lib/api";
import { rupees, showTime } from "@/lib/format";

export const metadata: Metadata = { title: "Marketplace" };

const PERIODS = ["today", "week", "month"] as const;
type Period = (typeof PERIODS)[number];
const LABEL: Record<Period, string> = { today: "Today", week: "Last 7 days", month: "Last 30 days" };

type Props = { searchParams: Promise<{ period?: string | string[] }> };
type Ranked = { name: string; detail: string; tickets: number; sales_paise: number };

function Busiest({ title, rows, empty }: { title: string; rows: Ranked[]; empty: string }) {
  const top = rows[0]?.tickets || 1;
  return (
    <Card className="grid content-start gap-4">
      <h2 className="font-cond text-2xl font-bold uppercase">{title}</h2>
      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ol className="grid list-none gap-4 p-0">
          {rows.map((r, i) => (
            <li key={r.name} className="grid gap-1.5">
              <div className="flex flex-col gap-0.5 sm:flex-row sm:items-baseline sm:justify-between sm:gap-3">
                <span className="min-w-0">
                  <span className="mr-2 font-mono text-sm text-ink-3">{i + 1}</span>
                  <b className="text-ink">{r.name}</b>
                  {!r.name.includes(r.detail) && <span className="text-sm text-muted-foreground"> {r.detail}</span>}
                </span>
                <span className="shrink-0 tabular-nums sm:text-right">
                  <b>{r.tickets.toLocaleString("en-IN")}</b> <span className="text-sm text-muted-foreground">tickets · {rupees(r.sales_paise)}</span>
                </span>
              </div>
              {/* one series, magnitude only: a bar without a track, the number beside it carries the value */}
              <span aria-hidden="true" className="h-1.5 rounded-r-sm bg-oxblood" style={{ width: `${Math.max(2, (r.tickets / top) * 100)}%` }} />
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

/** T7 · marketplace: tickets, sales, Frontrow's fee and the busiest films and cinemas. */
export default async function MarketplacePage({ searchParams }: Props) {
  const raw = (await searchParams).period;
  const period: Period = PERIODS.includes(raw as Period) ? (raw as Period) : "today";
  const m = await api("/staff/marketplace", { auth: true, searchParams: { period } });
  const tiles = [
    { label: "Tickets booked", value: m.tickets.toLocaleString("en-IN"), sub: `${m.orders.toLocaleString("en-IN")} ${m.orders === 1 ? "booking" : "bookings"}, for any show` },
    {
      label: "Ticket sales",
      value: rupees(m.sales_paise),
      sub: `Before the fee; ${m.counter_paise ? `${rupees(m.counter_paise)} cash at box offices` : "all online"}`,
    },
    // A flat ₹30 per online ticket, so as a share of sales it moves with the price mix: say what it is.
    { label: "Frontrow fee", value: rupees(m.fee_paise), sub: "₹30 on each ticket booked online" },
  ];
  return (
    <>
      <PageHead
        title="Marketplace"
        sub={`Bookings paid ${period === "today" ? "since midnight (IST)" : `in the ${LABEL[period].toLowerCase()}`} across every cinema, whatever the show date; refunds are left out. Updated ${showTime(m.cached_at)}, refreshed every minute.`}
      />
      <Tabs current={period} items={PERIODS.map((p) => ({ key: p, href: `/staff/marketplace?period=${p}`, label: LABEL[p] }))} />
      {m.orders === 0 ? (
        <Empty title="No sales yet" body={period === "today" ? "Nothing sold since midnight. Try the last 7 days." : "Nothing sold in this period."} />
      ) : (
        <div className="grid gap-4">
          <dl className="grid gap-4 sm:grid-cols-3">
            {tiles.map((t) => (
              <Card key={t.label} className="grid gap-1">
                <dt className="text-sm font-semibold text-ink-2">{t.label}</dt>
                <dd className="m-0 font-cond text-[clamp(36px,5vw,52px)] leading-none font-extrabold tabular-nums">{t.value}</dd>
                <dd className="m-0 text-sm text-muted-foreground">{t.sub}</dd>
              </Card>
            ))}
          </dl>
          <div className="grid gap-4 lg:grid-cols-2">
            <Busiest title="Busiest films" rows={m.films} empty="No films sold yet." />
            <Busiest title="Busiest cinemas" rows={m.cinemas} empty="No cinemas sold yet." />
          </div>
        </div>
      )}
    </>
  );
}
