"use client";

import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { messageOf, send } from "@/lib/client";
import { DEMO_REASON } from "./ui";

/** Send again what didn't go out (email was off, or the SMTP server refused), 25 a press. */
export function RetryEmails({ stuck, demo }: { stuck: number; demo: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const noteId = useId();

  async function retry() {
    setBusy(true);
    setError("");
    try {
      await send("POST", "/staff/outbox/retry");
      router.refresh();
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid justify-items-start gap-2">
      <Button onClick={() => void retry()} disabled={demo || busy} aria-describedby={demo ? noteId : undefined}>
        {busy ? "Sending…" : `Send the ${stuck} unsent ${stuck === 1 ? "email" : "emails"}`}
      </Button>
      {demo && (
        <p id={noteId} className="text-sm text-ink-2">
          {DEMO_REASON}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-red-dark">
          {error}
        </p>
      )}
    </div>
  );
}
