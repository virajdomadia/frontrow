import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import { RefreshControl, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, call, type Schemas } from "@/lib/api";
import { rupees } from "@/lib/format";
import { useSession } from "@/lib/session";
import { Body, Button, s, Stat, Title } from "@/lib/ui";

type Market = Schemas["Marketplace"];

/** Frontrow staff on the phone: today's marketplace, read-only. The rest stays on the website. */
export default function Staff() {
  const router = useRouter();
  const { token, signOut } = useSession();
  const [data, setData] = useState<Market | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await call<Market>("/staff/marketplace?period=today", { token }));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load today's numbers.");
    } finally {
      setLoading(false);
    }
  }, [token]);
  useFocusEffect(useCallback(() => void load(), [load]));

  return (
    <SafeAreaView style={s.page}>
      <ScrollView contentContainerStyle={s.pad} refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}>
        <Title>Marketplace today</Title>
        {error ? <Text style={s.error}>{error}</Text> : null}
        {data ? (
          <>
            <View style={s.card}>
              <Stat value={rupees(data.sales_paise)} label="ticket sales today" />
              <View style={{ flexDirection: "row" }}>
                <Stat value={data.tickets} label={data.tickets === 1 ? "ticket" : "tickets"} />
                <Stat value={rupees(data.fee_paise)} label="Frontrow fees" tone="mint" />
              </View>
            </View>
            <Text style={s.label}>Busiest films</Text>
            <View style={s.card}>
              {data.films.length === 0 ? <Body muted>No sales yet today.</Body> : null}
              {data.films.map((f) => (
                <View key={f.name} style={{ flexDirection: "row", gap: 12 }}>
                  <View style={{ flex: 1 }}>
                    <Body>{f.name}</Body>
                  </View>
                  <Body muted>{f.tickets === 1 ? "1 ticket" : `${f.tickets} tickets`}</Body>
                </View>
              ))}
            </View>
          </>
        ) : !error ? (
          <Body muted>Loading today's numbers...</Body>
        ) : null}
        <Body muted>Catalogue, refunds, payouts and moderation are on the website's staff area.</Body>
        <Button
          label="Sign out"
          kind="quiet"
          onPress={async () => {
            await signOut();
            router.replace("/sign-in");
          }}
        />
      </ScrollView>
    </SafeAreaView>
  );
}
