import { useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { Body, Button, Chip, s } from "@/lib/ui";

type Line = Schemas["ShowWaitlist"];

/** A full show's waitlist: join with a seat count, see your place, claim seats when offered. */
export function Waitlist({ showId, count }: { showId: string; count: number }) {
  const router = useRouter();
  const { token } = useSession();
  const [line, setLine] = useState<Line | null>(null);
  const [seats, setSeats] = useState(Math.min(count, 4));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => call<Line>(`/shows/${showId}/waitlist`, { token }).then(setLine, () => undefined), [showId, token]);
  useEffect(() => void load(), [load]);

  async function run(job: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await job();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
      void load();
    }
  }

  const mine = line?.mine;
  return (
    <View style={s.card}>
      <Text style={s.h2}>This show is full</Text>
      {mine?.status === "offered" ? (
        <>
          <Body>{`Seats ${mine.offered_seats.join(", ")} are yours to claim until ${mine.offered_until ? istTime(mine.offered_until) : "soon"}.`}</Body>
          <Button
            label="Claim and pay"
            busy={busy}
            onPress={() =>
              run(async () => {
                const got = await call<Schemas["Claimed"]>(`/waitlist/${mine.id}/claim`, { token, body: {} });
                const order = await call<Schemas["Order"]>("/orders", { token, body: { show_id: showId, seat_ids: got.seat_ids } });
                router.push({ pathname: "/pay/[orderId]", params: { orderId: order.id } });
              })
            }
          />
        </>
      ) : mine?.status === "waiting" ? (
        <>
          <Body>{`You're number ${mine.position} in line for ${mine.seats} ${mine.seats === 1 ? "seat" : "seats"}. If seats come free, we offer them to you here and by notification.`}</Body>
          <Button label="Leave the waitlist" kind="quiet" busy={busy} onPress={() => run(() => call(`/waitlist/${mine.id}`, { method: "DELETE", token }))} />
        </>
      ) : line?.can_join ? (
        <>
          <Body>{`${line.waiting} ${line.waiting === 1 ? "person is" : "people are"} waiting. Join, and if seats come free they're offered in line order.`}</Body>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {[1, 2, 3, 4, 5, 6].map((k) => (
              <Chip key={k} label={String(k)} on={seats === k} onPress={() => setSeats(k)} />
            ))}
          </View>
          <Button label={`Join the waitlist for ${seats}`} busy={busy} onPress={() => run(() => call(`/shows/${showId}/waitlist`, { token, body: { seats } }))} />
        </>
      ) : (
        <Body muted>Every seat is taken right now. Seats on hold can come free in a few minutes, so check back.</Body>
      )}
      {error ? (
        <Text style={s.error} accessibilityRole="alert">
          {error}
        </Text>
      ) : null}
    </View>
  );
}
