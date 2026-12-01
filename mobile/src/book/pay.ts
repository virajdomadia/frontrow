import * as Linking from "expo-linking";
import { NativeModules, Platform, TurboModuleRegistry } from "react-native";
import { WEB_URL, type Schemas } from "@/lib/api";
import { color } from "@/lib/theme";
import { payMode } from "./logic";

type Order = Schemas["Order"];
export type Paid = { razorpay_payment_id: string; razorpay_signature: string };

/** Razorpay's native SDK is in the APK / dev build only; Expo Go doesn't have it. */
const hasNativeSdk = () => !!(NativeModules.RNRazorpayCheckout ?? TurboModuleRegistry.get("RNRazorpayCheckout"));

export const modeOf = (order: Order) => payMode(order.gateway, Platform.OS, Platform.OS !== "web" && hasNativeSdk());

const options = (order: Order) => ({
  key: order.key_id,
  order_id: order.razorpay_order_id,
  amount: order.total_paise,
  currency: "INR",
  name: "Frontrow",
  description: `${order.show.film.title}, ${order.seats.length} ${order.seats.length === 1 ? "seat" : "seats"}`,
  prefill: { name: order.customer.name, email: order.customer.email },
  notes: { order_id: order.id },
  theme: { color: color.red },
});

/** The native checkout sheet (Razorpay test mode with test keys). Rejects when dismissed or failed. */
export async function payNative(order: Order): Promise<Paid> {
  // Loaded only here: importing it in Expo Go would fail on the missing native module.
  const RazorpayCheckout = (await import("react-native-razorpay")).default;
  return RazorpayCheckout.open(options(order));
}

type Rzp = { open: () => void; on: (e: string, cb: (r: { error?: { description?: string } }) => void) => void };

/** The browser build: Razorpay's own checkout.js, as on the website. */
export function payWeb(order: Order): Promise<Paid> {
  return new Promise((resolve, reject) => {
    const w = globalThis as unknown as { Razorpay?: new (o: object) => Rzp; document: Document };
    const open = () => {
      const rzp = new w.Razorpay!({ ...options(order), handler: resolve, modal: { ondismiss: () => reject(new Error("dismissed")) } });
      rzp.on("payment.failed", (r) => reject(new Error(r.error?.description ?? "The payment failed")));
      rzp.open();
    };
    if (w.Razorpay) return open();
    const script = w.document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.onload = open;
    script.onerror = () => reject(new Error("Couldn't load Razorpay"));
    w.document.body.appendChild(script);
  });
}

/**
 * Expo Go: the website's checkout page pays and sends the browser back to this app's pay screen
 * with the payment id and signature, which the api verifies (the webhook confirms it anyway).
 */
export function browserCheckout(order: Order): Promise<unknown> {
  const back = Linking.createURL(`pay/${order.id}`);
  const q = new URLSearchParams({
    key: order.key_id ?? "",
    order: order.razorpay_order_id ?? "",
    amount: String(order.total_paise),
    film: order.show.film.title,
    back,
  });
  return Linking.openURL(`${WEB_URL}/app-pay?${q}`);
}
