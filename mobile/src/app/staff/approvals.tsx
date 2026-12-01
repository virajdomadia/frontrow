import { useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istDay } from "@/lib/format";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { Body, Button, Field, s } from "@/lib/ui";
import { TabTitle } from "@/lib/TabTitle";

type Business = Schemas["StaffBusiness"];

/** The approvals queue: cinemas waiting to go live. Approve, or reject with a reason. */
export default function Approvals() {
  const { token } = useSession();
  const [queue, setQueue] = useState<Business[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setQueue(await call<Business[]>("/staff/businesses?status=pending", { token }));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load the queue.");
    } finally {
      setLoading(false);
    }
  }, [token]);
  useFocusEffect(useCallback(() => void load(), [load]));

  return (
    <SafeAreaView style={s.page} edges={["top"]}>
      <ScrollView contentContainerStyle={s.pad} refreshControl={<RefreshControl refreshing={loading && !!queue} onRefresh={load} />} keyboardShouldPersistTaps="handled">
        <TabTitle title="Approvals" />
        {error ? (
          <Text style={s.error} accessibilityRole="alert">
            {error}
          </Text>
        ) : null}
        {queue?.length === 0 ? <Body muted>No cinemas waiting. New registrations show up here, with a notification.</Body> : null}
        {!queue && !error ? <Body muted>Loading...</Body> : null}
        {queue?.map((b) => <Pending key={b.id} business={b} onDone={load} />)}
      </ScrollView>
    </SafeAreaView>
  );
}

function Pending({ business: b, onDone }: { business: Business; onDone: () => void }) {
  const { token, me } = useSession();
  const look = !!me?.is_demo; // demo staff only look: say so before the tap, not after
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function decide(action: "approve" | "reject") {
    setBusy(action);
    setError(null);
    try {
      await call(`/staff/businesses/${b.id}`, { method: "PATCH", token, body: { action, note: note.trim() || null } });
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "That didn't save. Try again.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <View style={s.card}>
      <Text style={st.name}>{b.name}</Text>
      <Text style={s.meta}>{`Registered ${istDay(b.created_at)}. ${b.phone}`}</Text>
      {b.owners.map((o) => (
        <Body key={o.email}>{`${o.name}, ${o.email}`}</Body>
      ))}
      <Body muted>
        {b.cinemas.length
          ? b.cinemas.map((c) => `${c.name} (${c.area}): ${c.screens} ${c.screens === 1 ? "screen" : "screens"}, ${c.seats} seats`).join("\n")
          : "No cinemas added yet."}
      </Body>
      {b.review_note ? <Body muted>{`Last note: ${b.review_note}`}</Body> : null}
      {rejecting ? (
        <>
          <Field label="Why (the owner sees this)" value={note} onChangeText={setNote} maxLength={300} multiline />
          <Button label="Reject" busy={busy === "reject"} disabled={note.trim().length < 3} onPress={() => decide("reject")} />
          <Button label="Cancel" kind="quiet" onPress={() => setRejecting(false)} />
        </>
      ) : (
        <>
          <View style={{ flexDirection: "row", gap: 10 }}>
            <View style={{ flex: 1 }}>
              <Button label="Approve" busy={busy === "approve"} disabled={look} onPress={() => decide("approve")} />
            </View>
            <View style={{ flex: 1 }}>
              <Button label="Reject" kind="quiet" disabled={look} onPress={() => setRejecting(true)} />
            </View>
          </View>
          {look ? <Text style={s.meta}>Demo staff can look but not approve or reject.</Text> : null}
        </>
      )}
      {error ? (
        <Text style={s.error} accessibilityRole="alert">
          {error}
        </Text>
      ) : null}
    </View>
  );
}

const st = StyleSheet.create({
  name: { fontFamily: font.cond, fontSize: 24, color: color.ink },
});
