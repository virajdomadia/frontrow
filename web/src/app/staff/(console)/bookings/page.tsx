import type { Metadata } from "next";
import { dateTime, stamp } from "@/components/owner/format";
import { SupportActions } from "@/components/staff/SupportActions";
import { staffMe } from "@/components/staff/session";
import { Card, Empty, PageHead, Pill } from "@/components/staff/ui";
import { SearchBox } from "@/components/movies/SearchBox";
import { api, ApiRequestError } from "@/lib/api";
import { rupees } from "@/lib/format";

export const metadata: Metadata = { title: "Support" };

type Props = { searchParams: Promise<{ q?: string | string[] }> };

const STATUS: Record<string, ["green" | "amber" | "red" | "grey" | "blue", string]> = {
  paid: ["green", "Paid"],
  pending: ["amber", "Not paid yet"],
  refunded: ["blue", "Refunded"],
  expired: ["grey", "Expired"],
  failed: ["red", "Payment failed"],
};

const REASON: Record<string, string> = {
  support: "by Frontrow support",
  show_cancelled: "the cinema cancelled the show",
  seat_sold: "paid after the seat was sold",
  seat_unavailable: "paid after the cinema blocked the seat",
};

const EMAIL: Record<string, string> = {
  ticket_resent: "Ticket resent",
  refunded: "Refund email",
  show_cancelled: "Cancellation email",
};
const EMAIL_STATUS: Record<string, string> = {
  sent: "sent",
  queued: "queued",
  failed: "failed",
  not_sent: "not sent (email is off)",
  logged: "logged (local)",
  skipped: "skipped (demo account)",
};
const ACTION: Record<string, string> = { refund: "Refunded", resend: "Resent the ticket" };

/** T6 · support: find a booking, see seats, payment and scans; resend the ticket; refund. */
export default async function BookingsPage({ searchParams }: Props) {
  const raw = (await searchParams).q;
  const q = (Array.isArray(raw) ? raw[0] : raw)?.trim() ?? "";
  const me = await staffMe();
  const demo = !!me?.is_demo;
  let found: Awaited<ReturnType<typeof api<"/staff/bookings">>> | null = null;
  let error = "";
  if (q) {
    try {
      found = await api("/staff/bookings", { auth: true, searchParams: { q } });
    } catch (e) {
      if (!(e instanceof ApiRequestError) || e.status !== 422) throw e;
      error = "Search by the booking ID on the ticket (8 characters) or the customer's email.";
    }
  }

  return (
    <>
      <PageHead title="Support" sub="Find a booking by its ID or the customer's email. Resend the ticket or refund it in full." />
      <SearchBox
        action="/staff/bookings"
        label="Booking ID or the customer's email"
        placeholder={demo ? "e.g. customer@frontrow.demo" : "Booking ID, e.g. 3F9A1C2B, or the customer's email"}
        maxLength={200}
        button="Find"
        defaultValue={q}
        className="mb-6 max-w-[640px]"
      />
      {demo && (
        <p className="-mt-3 mb-6 text-sm text-muted-foreground">
          Demo staff find only demo bookings (try <b className="text-ink">customer@frontrow.demo</b>), with names and emails masked.
        </p>
      )}
      {error && (
        <p role="alert" className="mb-6 rounded-btn bg-red-dark/10 px-3 py-2 text-sm font-medium text-red-dark">
          {error}
        </p>
      )}

      {!q ? (
        <Empty title="Who needs help?" body="Customers quote the booking ID printed under the QR on their ticket. An email finds all their bookings, newest first." />
      ) : found && found.length === 0 ? (
        <Empty title="No booking found" body="Check the ID for typos, or try the email the customer signed in with." />
      ) : (
        <ul className="grid list-none gap-4 p-0">
          {found?.map((b) => {
            const [tone, label] = STATUS[b.status] ?? ["grey", b.status];
            const scanned = b.seats.filter((s) => s.checked_in_at).length;
            return (
              <li key={b.id}>
                <Card className="grid gap-5 lg:grid-cols-[1fr_320px]">
                  <div className="grid content-start gap-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="grid gap-1">
                        <h2 className="font-cond text-3xl leading-none font-extrabold uppercase">
                          {b.show.film.title} <span className="font-mono text-xl text-ink-2">#{b.booking_id}</span>
                        </h2>
                        <p className="text-sm text-muted-foreground">
                          {b.show.cinema.name} · {b.show.screen_name} · {dateTime(b.show.starts_at)}
                        </p>
                      </div>
                      <div className="flex gap-2">
                        {b.channel === "counter" && <Pill tone="grey">Counter</Pill>}
                        <Pill tone={tone}>{label}</Pill>
                      </div>
                    </div>

                    <dl className="grid gap-3 text-sm sm:grid-cols-[110px_1fr]">
                      <dt className="font-semibold text-ink-2">Customer</dt>
                      <dd className="m-0">{b.customer ? `${b.customer.name} · ${b.customer.email}` : "Walk-in (counter sale)"}</dd>
                      <dt className="font-semibold text-ink-2">Seats</dt>
                      <dd className="m-0 flex flex-wrap gap-1.5">
                        {b.seats.map((s) => (
                          <span
                            key={s.label}
                            title={s.checked_in_at ? `Scanned in ${stamp(s.checked_in_at)}` : "Not scanned yet"}
                            className={`rounded-sm px-2 py-0.5 font-mono text-[13px] ${s.checked_in_at ? "bg-mint/15 text-[#1f6e58]" : "bg-ink/8 text-ink"}`}
                          >
                            {s.label}
                            {s.checked_in_at && " ✓"}
                          </span>
                        ))}
                        <span className="text-ink-3">
                          {b.status === "paid" ? (scanned ? `${scanned} of ${b.seats.length} scanned in` : "none scanned in yet") : ""}
                        </span>
                      </dd>
                      <dt className="font-semibold text-ink-2">Payment</dt>
                      <dd className="m-0">
                        {rupees(b.total_paise)}
                        <span className="text-muted-foreground">
                          {" "}
                          ({rupees(b.subtotal_paise)} tickets + {rupees(b.fee_paise)} fee)
                          {b.payment_method && ` · ${b.payment_method}`}
                          {b.paid_at && ` · paid ${stamp(b.paid_at)}`}
                        </span>
                        {b.payment_id && <div className="font-mono text-xs text-ink-3">{b.payment_id}</div>}
                      </dd>
                      {b.status === "refunded" && (
                        <>
                          <dt className="font-semibold text-ink-2">Refund</dt>
                          <dd className="m-0">
                            {REASON[b.refund_reason ?? ""] ?? b.refund_reason}
                            {b.refund_pending && <span className="text-[#8a4a10]"> · waiting on the bank</span>}
                          </dd>
                        </>
                      )}
                      {b.emails.length > 0 && (
                        <>
                          <dt className="font-semibold text-ink-2">Emails</dt>
                          <dd className="m-0 grid gap-0.5">
                            {b.emails.map((e, i) => (
                              <span key={i}>
                                {EMAIL[e.kind] ?? e.kind}: {EMAIL_STATUS[e.status] ?? e.status} <span className="text-ink-3">{stamp(e.at)}</span>
                              </span>
                            ))}
                          </dd>
                        </>
                      )}
                      {b.history.length > 0 && (
                        <>
                          <dt className="font-semibold text-ink-2">History</dt>
                          <dd className="m-0 grid gap-0.5">
                            {b.history.map((h, i) => (
                              <span key={i}>
                                {ACTION[h.action] ?? h.action} by {h.staff} <span className="text-ink-3">{stamp(h.at)}</span>
                                {h.note && <span className="block text-muted-foreground">&ldquo;{h.note}&rdquo;</span>}
                              </span>
                            ))}
                          </dd>
                        </>
                      )}
                    </dl>
                  </div>
                  <div className="border-t border-dashed border-ink/20 pt-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-5">
                    <SupportActions
                      id={b.id}
                      demo={demo}
                      canResend={b.status === "paid" && b.channel === "online"}
                      canRefund={b.channel === "online" && (b.status === "paid" || (b.refund_pending && b.refund_reason === "support")) && scanned === 0}
                      why={
                        b.channel === "counter"
                          ? "A counter sale is refunded in cash at the box office."
                          : scanned
                            ? "A ticket was scanned in at the door, so it can't be refunded here."
                            : b.status === "refunded"
                              ? b.refund_pending
                                ? "Refund in progress: the bank hasn't confirmed it yet."
                                : "Refunded in full."
                              : b.status !== "paid"
                                ? "Nothing was charged."
                                : ""
                      }
                      total={rupees(b.total_paise)}
                    />
                  </div>
                </Card>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}
