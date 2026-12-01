import * as Brightness from "expo-brightness";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { Linking, Platform, ScrollView, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ReviewBox } from "@/book/ReviewBox";
import { ApiError, call, WEB_URL, type Schemas } from "@/lib/api";
import { istDay, istTime } from "@/lib/format";
import { Qr } from "@/lib/Qr";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { Body, Button, s } from "@/lib/ui";
import { calendarLink } from "@/wallet/core";
import { keep, kept } from "@/wallet/store";

type Bundle = Schemas["TicketBundle"];

/**
 * The M-ticket: one QR per seat for the door, and the review box once you've been in. Every
 * load saves the tickets on the phone (M3), so with no signal the saved copy opens instead; the
 * screen turns the brightness up while it's open so the door's camera reads the QR.
 */
export default function Ticket() {
  const router = useRouter();
  const { orderId } = useLocalSearchParams<{ orderId: string }>();
  const { token } = useSession();
  const { width } = useWindowDimensions();
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const b = await call<Bundle>(`/tickets/${orderId}`, { token });
      setBundle(b);
      setOffline(null);
      await keep(b).catch(() => undefined);
    } catch (e) {
      const saved = await kept(orderId).catch(() => null);
      if (saved) return (setBundle(saved), setOffline(saved.saved_at));
      setError(
        e instanceof ApiError && e.status === 0
          ? "No signal, and this ticket isn't saved on the phone yet. Upcoming tickets save themselves when you open Tickets with signal."
          : e instanceof ApiError
            ? e.message
            : "Couldn't load the tickets.",
      );
    }
  }, [orderId, token]);
  useEffect(() => void load(), [load]);

  useFocusEffect(
    useCallback(() => {
      if (Platform.OS === "web") return;
      let before: number | null = null;
      void Brightness.getBrightnessAsync()
        .then((b) => ((before = b), Brightness.setBrightnessAsync(1)))
        .catch(() => undefined);
      return () => void (before !== null && Brightness.setBrightnessAsync(before).catch(() => undefined));
    }, []),
  );

  const done = () => (router.canGoBack() ? router.back() : router.replace("/customer/tickets"));
  if (!bundle)
    return (
      <SafeAreaView style={[s.page, s.pad]}>
        <Body muted>{error ?? "Loading your tickets..."}</Body>
        <Button label="Back" kind="quiet" onPress={done} />
      </SafeAreaView>
    );

  const { order, tickets, review } = bundle;
  const qr = Math.min(width - 80, 320);
  return (
    <SafeAreaView style={s.page} edges={["top", "bottom"]}>
      <ScrollView contentContainerStyle={[s.pad, { paddingBottom: 40 }]}>
        <Text style={st.title}>{order.show.film.title}</Text>
        <Body>{`${istDay(order.show.starts_at)}, ${istTime(order.show.starts_at)}`}</Body>
        <Body muted>{`${order.show.cinema.name}, ${order.show.screen_name}. ${order.show.language} ${order.show.format}`}</Body>
        {offline ? <Text style={st.offline}>{`No signal: this is the copy saved on your phone at ${istTime(offline)}. It scans the same.`}</Text> : null}
        {tickets.map((t) => (
          <View key={t.id} style={[s.card, { alignItems: "center" }]}>
            <Text style={st.seat}>{t.label}</Text>
            <Text style={s.meta}>{t.tier_label}</Text>
            <Qr value={t.qr_token} size={qr} />
            <Text style={s.meta}>{t.checked_in_at ? `Scanned in at ${istTime(t.checked_in_at)}` : "Show this at the door."}</Text>
          </View>
        ))}
        <Button label="Add to calendar" kind="quiet" onPress={() => void Linking.openURL(calendarLink(bundle, WEB_URL))} />
        {review && !offline ? <ReviewBox slug={order.show.film.slug} review={review} onDone={load} /> : null}
        <Button label="Done" kind="quiet" onPress={done} />
      </ScrollView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  title: { fontFamily: font.cond, fontSize: 30, color: color.ink },
  seat: { fontFamily: font.cond, fontSize: 40, color: color.oxblood },
  offline: { fontSize: 14, fontWeight: "600", color: color.amberInk, backgroundColor: "#F6E3CF", padding: 10, borderRadius: 6 },
});
