import type { Metadata } from "next";
import { AppPay } from "@/components/checkout/AppPay";
import { appReturn } from "@/lib/app-links";

export const metadata: Metadata = { title: "Pay for your tickets", robots: { index: false } };

/**
 * v4 M2: the phone app's Razorpay checkout when it runs in Expo Go (which has no Razorpay SDK).
 * The app opens this page with its order's public Razorpay details; Razorpay pays; the page sends
 * the browser back to the app with the payment id and signature, and the app verifies them with
 * the api. No session here: nothing is trusted from this page except Razorpay's signature.
 */
export default async function AppPayPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const q = await searchParams;
  const back = appReturn(q.back ?? null);
  const amount = Number(q.amount);
  const ok = back && q.key?.startsWith("rzp_") && q.order?.startsWith("order_") && Number.isInteger(amount) && amount > 0;
  return (
    <main id="main" className="mx-auto grid min-h-[100dvh] w-[min(480px,100%-32px)] content-center gap-4 py-10">
      {ok ? (
        <AppPay keyId={q.key!} orderId={q.order!} amount={amount} film={(q.film ?? "").slice(0, 120)} back={back} />
      ) : (
        <p className="text-muted-foreground">This payment link isn&apos;t complete. Go back to the Frontrow app and tap Pay again.</p>
      )}
    </main>
  );
}
