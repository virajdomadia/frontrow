import { useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { ScrollView, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ReviewBox } from "@/book/ReviewBox";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istDay, istTime } from "@/lib/format";
import { Qr } from "@/lib/Qr";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { Body, Button, s } from "@/lib/ui";

type Bundle = Schemas["TicketBundle"];

/** The M-ticket: one QR per seat for the door, and the review box once you've been in. */
export default function Ticket() {
  const router = useRouter();
  const { orderId } = useLocalSearchParams<{ orderId: string }>();
  const { token } = useSession();
  const { width } = useWindowDimensions();
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    () => call<Bundle>(`/tickets/${orderId}`, { token }).then(setBundle, (e) => setError(e instanceof ApiError ? e.message : "Couldn't load the tickets.")),
    [orderId, token],
  );
  useEffect(() => void load(), [load]);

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
        {tickets.map((t) => (
          <View key={t.id} style={[s.card, { alignItems: "center" }]}>
            <Text style={st.seat}>{t.label}</Text>
            <Text style={s.meta}>{t.tier_label}</Text>
            <Qr value={t.qr_token} size={qr} />
            <Text style={s.meta}>{t.checked_in_at ? `Scanned in at ${istTime(t.checked_in_at)}` : "Show this at the door."}</Text>
          </View>
        ))}
        {review ? <ReviewBox slug={order.show.film.slug} review={review} onDone={load} /> : null}
        <Button label="Done" kind="quiet" onPress={done} />
      </ScrollView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  title: { fontFamily: font.cond, fontSize: 30, color: color.ink },
  seat: { fontFamily: font.cond, fontSize: 40, color: color.oxblood },
});
