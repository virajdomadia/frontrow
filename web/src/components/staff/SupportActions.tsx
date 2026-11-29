"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { inputClass, labelClass } from "@/components/auth/CodeSignIn";
import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api-error";
import { messageOf, send } from "@/lib/client";
import { DEMO_REASON, FormError } from "./ui";

function friendly(e: unknown) {
  if (e instanceof ApiRequestError && e.body.code === "demo_read_only") return DEMO_REASON;
  return messageOf(e);
}

/** T6: resend the ticket email, or refund in full with a reason kept in the audit log. */
export function SupportActions({
  id,
  demo,
  canResend,
  canRefund,
  why,
  total,
}: {
  id: string;
  demo: boolean;
  canResend: boolean;
  canRefund: boolean;
  why: string;
  total: string;
}) {
  const router = useRouter();
  const [refunding, setRefunding] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<"" | "resend" | "refund">("");
  const [error, setError] = useState("");
  const [done, setDone] = useState("");

  async function act(kind: "resend" | "refund") {
    setBusy(kind);
    setError("");
    setDone("");
    try {
      const b = await send<{ emails: { kind: string; status: string }[] }>("POST", `/staff/orders/${id}/${kind}`, kind === "refund" ? { reason } : undefined);
      setRefunding(false);
      setReason("");
      // Say what actually happened to the email: with SMTP off it is recorded, not sent.
      const last = b.emails.filter((e) => e.kind === "ticket_resent").at(-1)?.status;
      setDone(kind === "resend" ? (last === "sent" ? "Ticket email sent again." : `Ticket email recorded but not sent (${last === "not_sent" ? "email is off on this site" : (last ?? "unknown")}). See Emails.`) : "");
      router.refresh();
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy("");
    }
  }

  const title = demo ? DEMO_REASON : undefined;
  return (
    <div className="grid content-start gap-3">
      {!refunding ? (
        <div className="flex flex-wrap gap-2">
          {canResend && (
            <Button type="button" size="sm" variant="paper" disabled={demo || !!busy} title={title} onClick={() => act("resend")}>
              {busy === "resend" ? "Sending…" : "Resend ticket"}
            </Button>
          )}
          {canRefund && (
            <Button type="button" size="sm" disabled={demo || !!busy} title={title} onClick={() => setRefunding(true)}>
              Refund…
            </Button>
          )}
        </div>
      ) : (
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void act("refund");
          }}
        >
          <label className={labelClass}>
            Why are you refunding it?
            <textarea
              required
              minLength={3}
              maxLength={300}
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className={inputClass}
              placeholder="e.g. Customer was charged twice by the bank."
            />
            <span className="text-xs font-normal text-ink-3">
              Kept in the audit log, not sent to the customer. The seats go back on sale.
            </span>
          </label>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" size="sm" disabled={demo || !!busy || reason.trim().length < 3}>
              {busy === "refund" ? "Refunding…" : `Refund ${total} in full`}
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setRefunding(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {why && <p className="text-sm text-muted-foreground">{why}</p>}
      {demo && (canResend || canRefund) && <p className="text-xs text-ink-3">{DEMO_REASON}</p>}
      {done && (
        <p role="status" className="text-sm font-medium text-[#1f6e58]">
          {done}
        </p>
      )}
      <FormError message={error} />
    </div>
  );
}
