import { useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { mmss } from "../../../../web/src/components/booking/holds.ts";
import { payClock } from "@/book/logic";
import { browserCheckout, modeOf, payNative, payWeb, type Paid } from "@/book/pay";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istDay, istTime, rupees } from "@/lib/format";
import { cancelHoldReminder, remindHold } from "@/lib/push";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { Body, Button, s } from "@/lib/ui";

type Order = Schemas["Order"];

/**
 * Pay for an order. Demo gateway: one test button. Razorpay (test mode): the native checkout in
 * the APK, checkout.js in the browser build, or, in Expo Go, the website's checkout page, which
 * comes back here with the payment. Paid → the ticket.
 */
export default function Pay() {
  const router = useRouter();
  const params = useLocalSearchParams<{ orderId: string; razorpay_payment_id?: string; razorpay_signature?: string }>();
  const { orderId } = params;
  const { token } = useSession();
  const [order, setOrder] = useState<Order | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now());
  const verified = useRef(false);

  const settle = useCallback(
    (o: Order) => {
      setOrder(o);
      if (o.status === "paid") router.replace({ pathname: "/ticket/[orderId]", params: { orderId: o.id } });
    },
    [router],
  );
  const load = useCallback(() => call<Order>(`/orders/${orderId}`, { token }).then(settle, (e) => setError(e instanceof ApiError ? e.message : "Couldn't load the order.")), [orderId, token, settle]);

  const verify = useCallback(
    async (p: Paid) => {
      setBusy(true);
      try {
        settle(await call<Order>(`/orders/${orderId}/verify`, { token, body: p }));
      } catch (e) {
        setError(e instanceof ApiError && e.status === 400 ? "We couldn't verify that payment. If money left your account it will be refunded automatically." : "Confirming your payment...");
      } finally {
        setBusy(false);
      }
    },
    [orderId, token, settle],
  );

  useEffect(() => {
    void load();
    // While the order waits, poll: the Razorpay webhook may confirm it before we do.
    const t = setInterval(() => void load(), 5000);
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => (clearInterval(t), clearInterval(tick));
  }, [load]);

  const holdEnds = order?.status === "pending" ? (order.hold_expires_at ?? order.pay_by) : null;
  useEffect(() => {
    if (holdEnds) void remindHold(holdEnds, 0, `/pay/${orderId}`);
    else void cancelHoldReminder();
  }, [holdEnds, orderId]);

  // Back from the website's checkout (Expo Go) with the payment in the link.
  useEffect(() => {
    if (verified.current || !params.razorpay_payment_id || !params.razorpay_signature) return;
    verified.current = true;
    void verify({ razorpay_payment_id: params.razorpay_payment_id, razorpay_signature: params.razorpay_signature });
  }, [params.razorpay_payment_id, params.razorpay_signature, verify]);

  async function pay() {
    if (!order) return;
    setError(null);
    const mode = modeOf(order);
    try {
      if (mode === "demo") {
        setBusy(true);
        settle(await call<Order>(`/orders/${order.id}/demo-pay`, { token, body: {} }));
      } else if (mode === "native") await verify(await payNative(order));
      else if (mode === "web") await verify(await payWeb(order));
      else await browserCheckout(order);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The payment didn't go through. No money was taken. Try again.");
    } finally {
      setBusy(false);
    }
  }

  if (!order)
    return (
      <SafeAreaView style={[s.page, s.pad]}>
        <Body muted>{error ?? "Loading your order..."}</Body>
        {error ? <Button label="My tickets" kind="quiet" onPress={() => router.replace("/customer/tickets")} /> : null}
      </SafeAreaView>
    );

  const clock = payClock(order, now);
  const open = clock.phase !== "closed";
  const again = () => router.replace({ pathname: "/book/[showId]", params: { showId: order.show.id } });
  const mode = modeOf(order);
  return (
    <SafeAreaView style={s.page} edges={["top", "bottom"]}>
      <ScrollView contentContainerStyle={s.pad}>
        <Text style={st.title}>{order.show.film.title}</Text>
        <Body muted>{`${istDay(order.show.starts_at)}, ${istTime(order.show.starts_at)}. ${order.show.cinema.name}, ${order.show.screen_name}`}</Body>
        <View style={s.card}>
          {order.seats.map((x) => (
            <View key={x.seat_id} style={st.line}>
              <Body>{`${x.label}, ${x.tier_label}`}</Body>
              <Body>{rupees(x.price_paise)}</Body>
            </View>
          ))}
          <View style={st.line}>
            <Body muted>Convenience fee</Body>
            <Body muted>{rupees(order.fee_paise)}</Body>
          </View>
          <View style={[st.line, { borderTopWidth: 1, borderTopColor: color.line, paddingTop: 10 }]}>
            <Text style={st.total}>Total</Text>
            <Text style={st.total}>{rupees(order.total_paise)}</Text>
          </View>
        </View>
        {open ? (
          <>
            {clock.phase === "held" ? (
              <Body muted>{`Your seats are held for ${mmss(clock.left)}.`}</Body>
            ) : (
              <Text style={st.lapsed} accessibilityLiveRegion="polite">
                {`Your hold ended, so the seats may go to someone else. You can still pay for ${mmss(clock.left)}: if they've gone, you're refunded automatically.`}
              </Text>
            )}
            <Button label={mode === "demo" ? `Pay ${rupees(order.total_paise)} (test)` : `Pay ${rupees(order.total_paise)}`} busy={busy} onPress={pay} />
            <Text style={s.meta}>
              {mode === "demo"
                ? "Demo payments: no money moves."
                : mode === "browser"
                  ? "Razorpay test mode opens in your browser (Expo Go has no Razorpay SDK) and comes back here. Card 4111 1111 1111 1111, any future date, any CVV, or UPI success@razorpay."
                  : "Razorpay test mode: card 4111 1111 1111 1111, any future date, any CVV, or UPI success@razorpay."}
            </Text>
          </>
        ) : order.status === "pending" ? (
          <>
            <Body>Time's up: the seats were released. Pick them again to book.</Body>
            <Button label="Pick seats again" onPress={again} />
          </>
        ) : (
          <>
            <Body>{`This order is ${order.status}.`}</Body>
            <Button label="My tickets" onPress={() => router.replace("/customer/tickets")} />
            <Button label="Back to the show" kind="quiet" onPress={again} />
          </>
        )}
        {error ? (
          <Text style={s.error} accessibilityRole="alert">
            {error}
          </Text>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  title: { fontFamily: font.cond, fontSize: 30, color: color.ink },
  line: { flexDirection: "row", justifyContent: "space-between", gap: 12 },
  total: { fontFamily: font.cond, fontSize: 22, color: color.ink },
  lapsed: { fontSize: 15, lineHeight: 21, color: color.amberInk },
});
