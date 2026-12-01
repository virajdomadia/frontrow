import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istDay, istTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { Body, s } from "@/lib/ui";
import { saveUpcoming, wallet, type Kept } from "@/wallet/store";
import { TabTitle } from "@/lib/TabTitle";

type Group = Schemas["TicketGroup"];

/**
 * Your tickets (upcoming first) and the waitlists you're in. Online, every upcoming order's
 * tickets are saved on the phone; offline, the list comes from that wallet instead.
 */
export default function Tickets() {
  const router = useRouter();
  const { token } = useSession();
  const [mine, setMine] = useState<Schemas["MyTickets"] | null>(null);
  const [lines, setLines] = useState<Schemas["WaitlistOut"][]>([]);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const fresh = await call<Schemas["MyTickets"]>("/my/tickets", { token });
      setMine(fresh);
      setOffline(false);
      setError(null);
      setLines(await call<Schemas["WaitlistOut"][]>("/my/waitlist", { token }));
      void saveUpcoming(token, fresh.upcoming.map((g) => g.order_id));
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) {
        const w = await wallet().catch(() => null);
        const group = (b: Kept): Group => ({
          order_id: b.order.id, show: b.order.show, seats: b.order.seats.map((x) => x.label),
          tier_labels: [], total_paise: b.order.total_paise, paid_at: b.order.paid_at, checked_in: 0,
        });
        // Waitlist offers are live and need the network to claim: not shown from a stale copy.
        if (w) return (setMine({ upcoming: w.upcoming.map(group), past: w.recent.map(group) }), setLines([]), setOffline(true), setError(null));
      }
      setError(e instanceof ApiError ? e.message : "Couldn't load your tickets.");
    } finally {
      setLoading(false);
    }
  }, [token]);
  useFocusEffect(useCallback(() => void load(), [load]));

  const open = (g: Group) => router.push({ pathname: "/ticket/[orderId]", params: { orderId: g.order_id } });
  const waiting = lines.filter((l) => l.status === "waiting" || l.status === "offered");
  return (
    <SafeAreaView style={s.page} edges={["top"]}>
      <ScrollView contentContainerStyle={s.pad} refreshControl={<RefreshControl refreshing={loading && !!mine} onRefresh={load} />}>
        <TabTitle title="Tickets" />
        {offline ? <Text style={st.offline}>No signal. These are the tickets saved on this phone; they open and scan as normal.</Text> : null}
        {error ? (
          <Text style={s.error} accessibilityRole="alert">
            {error}
          </Text>
        ) : null}
        {waiting.map((l) => (
          <Pressable
            key={l.id}
            accessibilityRole="button"
            style={[s.card, { borderColor: color.amber }]}
            onPress={() => router.push({ pathname: "/book/[showId]", params: { showId: l.show.id } })}
          >
            <Text style={st.film}>{l.show.film.title}</Text>
            <Text style={[s.meta, { color: color.amberInk, fontWeight: "600" }]}>
              {l.status === "offered" ? `Seats on offer: ${l.offered_seats.join(", ")}. Tap to claim.` : `Waitlist: number ${l.position} for ${l.seats}`}
            </Text>
          </Pressable>
        ))}
        {mine ? (
          <>
            {mine.upcoming.length === 0 ? <Body muted>No upcoming tickets. Book a film from Movies.</Body> : null}
            {mine.upcoming.map((g) => (
              <Row key={g.order_id} group={g} onPress={() => open(g)} />
            ))}
            {mine.past.length ? <Text style={s.h2}>Past</Text> : null}
            {mine.past.map((g) => (
              <Row key={g.order_id} group={g} onPress={() => open(g)} past />
            ))}
          </>
        ) : !error ? (
          <Body muted>Loading...</Body>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

function Row({ group, onPress, past }: { group: Group; onPress: () => void; past?: boolean }) {
  return (
    <Pressable accessibilityRole="button" onPress={onPress} style={({ pressed }) => [s.card, past && { opacity: 0.75 }, pressed && { transform: [{ scale: 0.99 }] }]}>
      <View style={{ flexDirection: "row", gap: 14 }}>
        <Text style={st.time}>{istTime(group.show.starts_at)}</Text>
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={st.film}>{group.show.film.title}</Text>
          <Text style={s.meta}>{`${istDay(group.show.starts_at)}. ${group.show.cinema.name}, ${group.show.screen_name}`}</Text>
          <Text style={s.meta}>{`Seats ${group.seats.join(", ")}`}</Text>
        </View>
      </View>
    </Pressable>
  );
}

const st = StyleSheet.create({
  time: { fontFamily: font.cond, fontSize: 26, color: color.oxblood, width: 64 },
  film: { fontSize: 17, fontWeight: "600", color: color.ink },
  offline: { fontSize: 14, fontWeight: "600", color: color.amberInk, backgroundColor: "#F6E3CF", padding: 10, borderRadius: 6 },
});
