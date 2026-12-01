import { useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istDay, istTime, rupees } from "@/lib/format";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { Body, Button, Field, s } from "@/lib/ui";
import { TabTitle } from "@/lib/TabTitle";

type Booking = Schemas["StaffBooking"];

/** Support on the phone: find a booking (ID, email or phone) and resend its ticket email. */
export default function Support() {
  const { token } = useSession();
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Booking[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search() {
    if (q.trim().length < 3) return;
    setBusy(true);
    setError(null);
    try {
      setFound(await call<Booking[]>(`/staff/bookings?q=${encodeURIComponent(q.trim())}`, { token }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't search. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={s.page} edges={["top"]}>
      <ScrollView contentContainerStyle={s.pad} keyboardShouldPersistTaps="handled">
        <TabTitle title="Support" />
        <Field label="Booking ID or customer email" value={q} onChangeText={setQ} autoCapitalize="none" autoCorrect={false} returnKeyType="search" onSubmitEditing={search} />
        <Button label="Find bookings" busy={busy} disabled={q.trim().length < 3} onPress={search} />
        {error ? (
          <Text style={s.error} accessibilityRole="alert">
            {error}
          </Text>
        ) : null}
        {found?.length === 0 ? <Body muted>No bookings match that.</Body> : null}
        {found?.map((b) => <Found key={b.id} booking={b} onChange={(n) => setFound((all) => all?.map((x) => (x.id === n.id ? n : x)) ?? null)} />)}
      </ScrollView>
    </SafeAreaView>
  );
}

function Found({ booking: b, onChange }: { booking: Booking; onChange: (b: Booking) => void }) {
  const { token, me } = useSession();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const last = b.emails[b.emails.length - 1];
  return (
    <View style={s.card}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 12 }}>
        <Text style={st.id}>{b.booking_id}</Text>
        <Text style={[s.meta, { fontWeight: "700", color: b.status === "paid" ? color.mintInk : color.amberInk }]}>{b.status.toUpperCase()}</Text>
      </View>
      <Body>{`${b.show.film.title}, ${istDay(b.show.starts_at)} ${istTime(b.show.starts_at)}`}</Body>
      <Text style={s.meta}>{`${b.show.cinema.name}. Seats ${b.seats.map((x) => `${x.label}${x.checked_in_at ? " (in)" : ""}`).join(", ")}. ${rupees(b.total_paise)}`}</Text>
      <Text style={s.meta}>{b.customer ? `${b.customer.name}, ${b.customer.email}` : "Counter sale"}</Text>
      <Text style={s.meta}>{last ? `Last email: ${last.kind}, ${last.status} at ${istTime(last.at)}` : "No emails yet."}</Text>
      {b.status === "paid" && b.customer ? (
        <Button
          label={me?.is_demo ? "Resend the ticket email (view only)" : "Resend the ticket email"}
          kind="quiet"
          busy={busy}
          disabled={!!me?.is_demo}
          onPress={async () => {
            setBusy(true);
            setNote(null);
            try {
              onChange(await call<Booking>(`/staff/orders/${b.id}/resend`, { token, body: {} }));
              setNote("Sent again.");
            } catch (e) {
              setNote(e instanceof ApiError ? e.message : "Couldn't resend. Try again.");
            } finally {
              setBusy(false);
            }
          }}
        />
      ) : null}
      {note ? <Text style={s.meta}>{note}</Text> : null}
    </View>
  );
}

const st = StyleSheet.create({
  id: { fontFamily: font.cond, fontSize: 22, color: color.ink, letterSpacing: 1 },
});
