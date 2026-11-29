"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { inputClass } from "@/components/auth/CodeSignIn";
import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api-error";
import { messageOf, send } from "@/lib/client";
import { refreshFilm } from "@/lib/revalidate";
import { DEMO_REASON, FormError } from "./ui";

/** T8 · Take an abusive review off the movie page, with a reason its author will see. */
export function RemoveReview({ id, slug, demo }: { id: string; slug: string; demo: boolean }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function remove(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await send("PATCH", `/staff/reviews/${id}`, { reason: reason.trim() });
      await refreshFilm(slug);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiRequestError && err.body.code === "demo_read_only" ? DEMO_REASON : messageOf(err));
      setBusy(false);
    }
  }

  if (!open)
    return (
      <Button variant="paper" size="sm" disabled={demo} title={demo ? DEMO_REASON : undefined} onClick={() => setOpen(true)}>
        Remove
      </Button>
    );
  return (
    <form onSubmit={remove} className="grid w-full gap-2 sm:w-[320px]">
      <label className="grid gap-1 text-sm text-ink-2">
        Why it&apos;s coming down
        <input value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} maxLength={300} required autoFocus className={inputClass} />
      </label>
      {error && <FormError message={error} />}
      <span className="flex gap-2">
        <Button type="submit" size="sm" disabled={busy || reason.trim().length < 3}>
          {busy ? "Removing…" : "Remove review"}
        </Button>
        <Button type="button" variant="paper" size="sm" onClick={() => setOpen(false)}>
          Keep it
        </Button>
      </span>
    </form>
  );
}
