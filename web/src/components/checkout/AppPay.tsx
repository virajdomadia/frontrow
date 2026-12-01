"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { rupeesExact } from "@/lib/format";

type Paid = { razorpay_payment_id: string; razorpay_signature: string };
type Rzp = { open: () => void; on: (event: string, cb: (r: { error?: { description?: string } }) => void) => void };

/** Razorpay's checkout.js for the app's order, then back to the app with the payment. */
export function AppPay({ keyId, orderId, amount, film, back }: { keyId: string; orderId: string; amount: number; film: string; back: string }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const done = (p: Paid) => {
    const url = new URL(back);
    url.searchParams.set("razorpay_payment_id", p.razorpay_payment_id);
    url.searchParams.set("razorpay_signature", p.razorpay_signature);
    window.location.href = url.toString();
  };

  function pay() {
    setBusy(true);
    setError("");
    const open = () => {
      const R = (window as unknown as { Razorpay: new (o: Record<string, unknown>) => Rzp }).Razorpay;
      const rzp = new R({
        key: keyId,
        order_id: orderId,
        amount,
        currency: "INR",
        name: "Frontrow",
        description: film,
        theme: { color: "#C92D3A" },
        handler: done,
        modal: { ondismiss: () => setBusy(false) },
      });
      rzp.on("payment.failed", (r) => {
        setBusy(false);
        setError(`${r.error?.description ?? "The payment failed"}. No money was taken. Try again.`);
      });
      rzp.open();
    };
    if ("Razorpay" in window) return open();
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = open;
    s.onerror = () => (setBusy(false), setError("Couldn't load Razorpay. Check your connection and try again."));
    document.head.appendChild(s);
  }

  return (
    <>
      <h1 className="font-cond text-4xl font-extrabold uppercase">{film || "Your tickets"}</h1>
      <p className="text-muted-foreground">
        Pay {rupeesExact(amount)} with Razorpay test mode, then you&apos;re sent back to the Frontrow app. Card 4111 1111 1111 1111, any
        future date, any CVV, or UPI success@razorpay.
      </p>
      <Button onClick={pay} disabled={busy}>
        {busy ? "Opening Razorpay..." : `Pay ${rupeesExact(amount)}`}
      </Button>
      {error && (
        <p role="alert" className="text-sm text-red-dark">
          {error}
        </p>
      )}
      <a href={back} className="text-sm underline underline-offset-4">
        Back to the app
      </a>
    </>
  );
}
