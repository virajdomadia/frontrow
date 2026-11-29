"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api-error";
import { messageOf, send } from "@/lib/client";
import { DEMO_REASON } from "./ui";

/** T8 · Mark one business's closed week paid: its statement is frozen, once, and audited. */
export function MarkPaid({ businessId, weekStart, label, demo }: { businessId: string; weekStart: string; label: string; demo: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function pay() {
    setBusy(true);
    setError("");
    try {
      await send("PATCH", "/staff/payouts", { business_id: businessId, week_start: weekStart });
      router.refresh();
    } catch (e) {
      setError(e instanceof ApiRequestError && e.body.code === "demo_read_only" ? DEMO_REASON : messageOf(e));
      setBusy(false);
    }
  }
  return (
    <span className="grid justify-items-end gap-1">
      <Button size="sm" disabled={demo || busy} title={demo ? DEMO_REASON : undefined} onClick={() => void pay()} aria-label={`Mark ${label} paid`}>
        {busy ? "Saving…" : "Mark paid"}
      </Button>
      {error && (
        <span role="alert" className="text-xs text-red-dark">
          {error}
        </span>
      )}
    </span>
  );
}
