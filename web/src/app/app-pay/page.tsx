import type { Metadata } from "next";
import { AppPay } from "@/components/checkout/AppPay";
import { api } from "@/lib/api";
import { appReturn } from "@/lib/app-links";

export const metadata: Metadata = { title: "Pay for your tickets", robots: { index: false } };

/**
 * v4 M2: the phone app's Razorpay checkout when it runs in Expo Go (which has no Razorpay SDK).
 * The app opens this page with its Frontrow order id and the order's signed `app_pay_token`; the
 * Razorpay key, order and amount come from the api, never from the link, so the page can't be
 * pointed at anyone else's Razorpay account. Razorpay pays; the page sends the browser back to the
 * app with the payment id and signature, and the app verifies them with the api.
 */
export default async function AppPayPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const q = await searchParams;
  const back = appReturn(q.back ?? null);
  const pay =
    back && q.order && q.token
      ? await api("/orders/{order_id}/app-pay", { params: { order_id: q.order }, searchParams: { token: q.token }, revalidate: 0 }).catch(() => null)
      : null;
  return (
    <main id="main" className="mx-auto grid min-h-[100dvh] w-[min(480px,100%-32px)] content-center gap-4 py-10">
      {pay && back ? (
        <AppPay keyId={pay.key_id} orderId={pay.razorpay_order_id} amount={pay.amount_paise} film={pay.film} back={back} />
      ) : (
        <p className="text-muted-foreground">
          This payment link isn&apos;t complete or has expired. Go back to the Frontrow app and tap Pay again.
        </p>
      )}
    </main>
  );
}
