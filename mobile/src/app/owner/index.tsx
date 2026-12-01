import { useRouter } from "expo-router";
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { istTime, rupees } from "@/lib/format";
import { useSession } from "@/lib/session";
import { color, font, radius } from "@/lib/theme";
import { nextShow, useToday, useTomorrow } from "@/lib/today";
import { Body, s, Stat } from "@/lib/ui";

/** Today board: today's sales and every show's fill, refreshed live; tap a show to scan its door. */
export default function Today() {
  const router = useRouter();
  const { me, signOut } = useSession();
  const { data, error, loading, load } = useToday();
  const tomorrow = useTomorrow(!!data && !nextShow(data.shows));
  const business = me?.businesses[0];

  return (
    <View style={s.page}>
      <View style={st.band}>
        <SafeAreaView edges={["top"]} style={st.bandRow}>
          <View style={{ flex: 1 }}>
            <Text style={st.cinema} numberOfLines={1}>
              {business?.name ?? "Your cinema"}
            </Text>
            <Text style={st.date}>Today{data ? `, ${new Date(data.date).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}` : ""}</Text>
          </View>
          <Pressable
            accessibilityRole="button"
            onPress={async () => {
              await signOut();
              router.replace("/sign-in");
            }}
            hitSlop={12}
          >
            <Text style={st.signOut}>Sign out</Text>
          </Pressable>
        </SafeAreaView>
      </View>
      <ScrollView contentContainerStyle={s.pad} refreshControl={<RefreshControl refreshing={loading && !!data} onRefresh={load} />}>
        {error ? (
          <Text style={s.error} accessibilityRole="alert">
            {error}
          </Text>
        ) : null}
        {!data && !error ? <Body muted>Loading today...</Body> : null}
        {data ? (
          <>
            <View style={[s.card, { flexDirection: "row" }]}>
              <Stat value={rupees(data.revenue_paise)} label="sales for today's shows" />
              <Stat value={data.tickets} label={data.tickets === 1 ? "ticket" : "tickets"} />
            </View>

            <Text style={st.h2}>Shows</Text>
            {data.shows.length === 0 ? <Body muted>No shows today.</Body> : null}
            {tomorrow?.length ? (
              <Body muted>{`Nothing left today. Next: tomorrow at ${istTime(tomorrow[0].starts_at)}, ${tomorrow.length} ${tomorrow.length === 1 ? "show" : "shows"}. Sell or block them on the Counter.`}</Body>
            ) : null}
            {data.shows.map((show) => {
              const over = Date.parse(show.ends_at) < Date.now();
              const cancelled = show.status === "cancelled";
              return (
                <Pressable
                  key={show.id}
                  accessibilityRole="button"
                  accessibilityHint="Opens the door scanner for this show"
                  disabled={cancelled}
                  onPress={() => router.push({ pathname: "/owner/door", params: { show: show.id } })}
                  style={({ pressed }) => [s.card, st.show, (over || cancelled) && { opacity: 0.6 }, pressed && { transform: [{ scale: 0.99 }] }]}
                >
                  <Text style={st.time}>{istTime(show.starts_at)}</Text>
                  <View style={{ flex: 1, gap: 4 }}>
                    <Text style={st.film} numberOfLines={1}>
                      {show.film.title}
                    </Text>
                    <Body muted>
                      {show.screen_name}, {show.language} {show.format}
                      {cancelled ? ", cancelled" : ""}
                    </Body>
                    <View style={st.fill} accessibilityLabel={`${show.sold} of ${show.seat_count} sold`}>
                      <View style={[st.fillSold, { flex: show.sold }]} />
                      <View style={{ flex: Math.max(show.seat_count - show.sold, 0) }} />
                    </View>
                    <Text style={st.meta}>
                      {show.sold}/{show.seat_count} sold, {show.checked_in} in
                    </Text>
                  </View>
                </Pressable>
              );
            })}

            <Text style={st.h2}>Latest sales</Text>
            {data.recent.length === 0 ? <Body muted>No sales yet today.</Body> : null}
            {data.recent.slice(0, 6).map((r) => (
              <View key={r.order_id} style={st.sale}>
                <View style={{ flex: 1 }}>
                  <Body>
                    {r.name}, {r.seats} {r.seats === 1 ? "seat" : "seats"}
                  </Body>
                  <Text style={st.meta}>
                    {r.film_title} {istTime(r.starts_at)}, {r.channel === "counter" ? "at the counter" : "online"} at {istTime(r.paid_at)}
                  </Text>
                </View>
                <Body>{rupees(r.amount_paise)}</Body>
              </View>
            ))}
          </>
        ) : null}
      </ScrollView>
    </View>
  );
}

const st = StyleSheet.create({
  band: { backgroundColor: color.oxblood, paddingHorizontal: 20, paddingBottom: 16 },
  bandRow: { flexDirection: "row", alignItems: "flex-end", gap: 12, paddingTop: 12 },
  cinema: { fontFamily: font.cond, fontSize: 30, color: color.oxbloodInk },
  date: { fontFamily: font.condSemi, fontSize: 17, color: "#F2C9B8" },
  signOut: { color: color.oxbloodInk, fontSize: 15, textDecorationLine: "underline", paddingBottom: 4 },
  h2: { fontFamily: font.cond, fontSize: 22, color: color.ink, marginTop: 6 },
  show: { flexDirection: "row", gap: 14, alignItems: "flex-start" },
  time: { fontFamily: font.cond, fontSize: 26, color: color.oxblood, width: 64 },
  film: { fontSize: 17, fontWeight: "600", color: color.ink },
  fill: { flexDirection: "row", height: 6, borderRadius: radius.chip, overflow: "hidden", backgroundColor: color.plum3, marginTop: 4 },
  fillSold: { backgroundColor: color.oxblood },
  meta: { fontSize: 13, color: color.ink2 },
  sale: { flexDirection: "row", gap: 12, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: color.line },
});
