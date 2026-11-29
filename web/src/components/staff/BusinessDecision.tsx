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

/** T4/T5: Approve (their shows go public), Reject, Suspend (with a reason the owner sees) or Reinstate. */
export function BusinessDecision({
  id,
  name,
  status,
  demo,
}: {
  id: string;
  name: string;
  status: string;
  demo: boolean;
}) {
  const router = useRouter();
  const [asking, setAsking] = useState<"reject" | "suspend" | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function decide(action: "approve" | "reject" | "suspend" | "reinstate") {
    setBusy(true);
    setError("");
    try {
      await send("PATCH", `/staff/businesses/${id}`, action === "reject" || action === "suspend" ? { action, note } : { action });
      setAsking(null);
      setNote("");
      router.refresh();
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
    }
  }

  const off = demo || busy;
  const title = demo ? DEMO_REASON : undefined;
  return (
    <div className="grid gap-3">
      {!asking ? (
        <div className="flex flex-wrap gap-2">
          {(status === "pending" || status === "rejected") && (
            <Button type="button" size="sm" disabled={off} title={title} onClick={() => decide("approve")}>
              {busy ? "Saving…" : status === "rejected" ? "Approve after all" : "Approve"}
            </Button>
          )}
          {status === "suspended" && (
            <Button type="button" size="sm" disabled={off} title={title} onClick={() => decide("reinstate")}>
              {busy ? "Saving…" : "Reinstate"}
            </Button>
          )}
          {status === "pending" && (
            <Button type="button" size="sm" variant="paper" disabled={off} title={title} onClick={() => setAsking("reject")}>
              Reject…
            </Button>
          )}
          {status === "verified" && (
            <Button type="button" size="sm" variant="paper" disabled={off} title={title} onClick={() => setAsking("suspend")}>
              Suspend…
            </Button>
          )}
        </div>
      ) : (
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void decide(asking);
          }}
        >
          <label className={labelClass}>
            {asking === "suspend" ? `Why are you suspending ${name}?` : `Why are you rejecting ${name}?`}
            <textarea
              required
              maxLength={300}
              rows={2}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className={inputClass}
              placeholder={
                asking === "suspend"
                  ? "e.g. Fire safety certificate expired. Send the renewed one to reinstate."
                  : "e.g. The phone number didn't answer. Please check it and resubmit."
              }
            />
            <span className="text-xs font-normal text-ink-3">
              {asking === "suspend"
                ? "Its shows leave the site straight away. Tickets already sold still work. The owner sees this reason."
                : "The owner sees this in their console and can fix and resubmit."}
            </span>
          </label>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" size="sm" disabled={off || !note.trim()}>
              {busy ? "Saving…" : asking === "suspend" ? "Suspend business" : "Reject business"}
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setAsking(null)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {demo && <p className="text-xs text-ink-3">{DEMO_REASON}</p>}
      <FormError message={error} />
    </div>
  );
}
