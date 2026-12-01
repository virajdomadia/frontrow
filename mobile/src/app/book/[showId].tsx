import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { clockOffset, mmss, pickTogether, remainingMs, takenNames } from "../../../../web/src/components/booking/holds.ts";
import { apartIn, fromSnapshot, indexLayout, statusOf, tierPalette, type Layout, type SeatSnapshot, type SeatState } from "../../../../web/src/components/seat-map/core.ts";
import { SeatMap, StateLegend, type Look } from "@/book/SeatMap";
import { Waitlist } from "@/book/Waitlist";
import { ApiError, call, type Schemas } from "@/lib/api";
import { certNote, istDay, istTime, rupees } from "@/lib/format";
import { cancelHoldReminder, remindHold } from "@/lib/push";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { Body, Button, Chip, s } from "@/lib/ui";

type Show = Schemas["ShowDetail"];
const MAX_SEATS = 10; // the api refuses holds over ten (too_many_seats)
const POLL_MS = 5000;

/**
 * Book a show: the certificate notice and "how many seats?", then the live map. Taps hold seats
 * through the same api as the website (all or none, 10 minutes), the map refreshes every few
 * seconds, and Continue opens the order for payment. A full show offers its waitlist instead.
 */
export default function Book() {
  const router = useRouter();
  const { showId } = useLocalSearchParams<{ showId: string }>();
  const { token } = useSession();
  const [show, setShow] = useState<Show | null>(null);
  const [layout, setLayout] = useState<Layout | null>(null);
  const [state, setState] = useState<SeatState | null>(null);
  const [offset, setOffset] = useState(0);
  const [count, setCount] = useState<number | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [expiresAt, setExpiresAt] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now());
  const busyRef = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const snap = await call<SeatSnapshot>(`/shows/${showId}/seats`, { token });
      setState(fromSnapshot(snap));
      setOffset(clockOffset(snap.server_time, Date.now()));
      if (!busyRef.current) {
        setSelected(snap.mine);
        setExpiresAt(snap.mine.length ? snap.mine_expires_at ?? null : null);
      }
    } catch {
      // the next poll tries again
    }
  }, [showId, token]);

  useEffect(() => {
    (async () => {
      try {
        const sh = await call<Show>(`/shows/${showId}`);
        setShow(sh);
        setLayout(await call<Layout>(sh.layout_url));
      } catch (e) {
        setNote(e instanceof ApiError ? e.message : "Couldn't load this show.");
      }
    })();
  }, [showId]);

  useFocusEffect(
    useCallback(() => {
      void refresh();
      const t = setInterval(() => void refresh(), POLL_MS);
      const tick = setInterval(() => setNow(Date.now()), 1000);
      return () => (clearInterval(t), clearInterval(tick));
    }, [refresh]),
  );

  const index = useMemo(() => (layout ? indexLayout(layout) : null), [layout]);
  const prices = useMemo(() => Object.fromEntries((show?.tiers ?? []).map((t) => [t.tier_key, t.price_paise])), [show]);
  const palette = useMemo(() => tierPalette(layout?.tiers ?? [], prices), [layout, prices]);
  const chosen = useMemo(() => new Set(selected), [selected]);

  const lookOf = useCallback(
    (id: string): Look => {
      const seat = index?.byId.get(id);
      if (!seat || !(seat.tier in prices) || !state) return "off";
      if (state.sold.has(id)) return "sold";
      if (chosen.has(id)) return "mine";
      const st = statusOf(state, id);
      return st === "mine" ? "free" : st;
    },
    [index, prices, state, chosen],
  );
  const nameOf = useCallback((id: string) => index?.byId.get(id)?.label ?? "That seat", [index]);

  /** Ask the server for exactly `want` (all or none); the answer is the selection. */
  const setHolds = useCallback(
    async (want: string[], gone: string[]) => {
      if (busyRef.current) return;
      busyRef.current = true;
      setBusy(true);
      try {
        if (gone.length) await call(`/shows/${showId}/holds`, { method: "DELETE", token, body: { seat_ids: gone } });
        if (want.length) {
          const granted = await call<Schemas["HoldGranted"]>(`/shows/${showId}/holds`, { token, body: { seat_ids: want } });
          setSelected(granted.held);
          setExpiresAt(granted.expires_at);
        } else {
          setSelected([]);
          setExpiresAt(null);
        }
        setNote(null);
      } catch (e) {
        const taken = e instanceof ApiError && e.code === "seat_taken" ? ((e.details?.taken as string[] | undefined) ?? []) : [];
        setNote(taken.length ? `${takenNames(taken, nameOf)}. Pick again.` : e instanceof ApiError ? e.message : "Couldn't hold that seat. Try again.");
      } finally {
        busyRef.current = false;
        setBusy(false);
        void refresh();
      }
    },
    [showId, token, nameOf, refresh],
  );

  const tap = useCallback(
    (id: string) => {
      const seat = index?.byId.get(id);
      if (!seat || !index || busyRef.current) return;
      const look = lookOf(id);
      if (look === "mine") return void setHolds(selected.filter((x) => x !== id), [id]);
      if (look !== "free") return setNote(`${nameOf(id)} is ${look === "off" ? "not on sale" : look === "held" ? "held by someone else" : "sold"}`);
      const want = count ?? 1;
      const row = index.rows[seat.rowIndex].seats;
      const isFree = (x: string) => lookOf(x) === "free";
      const apart = apartIn(index); // never "together" across the aisle
      if (selected.length >= want) return void setHolds(pickTogether(row, id, want, isFree, apart), selected); // move the group here
      void setHolds([...selected, ...pickTogether(row, id, want - selected.length, isFree, apart)], []);
    },
    [index, lookOf, selected, count, nameOf, setHolds],
  );

  useEffect(() => {
    // "2 minutes left on your hold", scheduled on the phone, moved whenever the hold changes
    if (selected.length && expiresAt) void remindHold(expiresAt, offset, `/book/${showId}`);
    else void cancelHoldReminder();
  }, [selected.length, expiresAt, offset, showId]);

  const left = remainingMs(expiresAt, now, offset);
  useEffect(() => {
    if (expiresAt && selected.length && left === 0) {
      setSelected([]);
      setExpiresAt(null);
      setNote("Your seats were released: 10 minutes are up. Pick again to hold them.");
    }
  }, [left, expiresAt, selected.length]);

  async function proceed() {
    if (!selected.length || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      const order = await call<Schemas["Order"]>("/orders", { token, body: { show_id: showId, seat_ids: selected } });
      router.push({ pathname: "/pay/[orderId]", params: { orderId: order.id } });
    } catch (e) {
      setNote(e instanceof ApiError ? e.message : "Couldn't start checkout. Try again.");
      void refresh();
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  if (!show || !index || !state)
    return (
      <SafeAreaView style={[s.page, s.pad]}>
        <Body muted>{note ?? "Loading the hall..."}</Body>
        <Button label="Back" kind="quiet" onPress={() => router.back()} />
      </SafeAreaView>
    );

  const onSale = index.seats.filter((x) => x.tier in prices).length;
  const full = show.seats_left === 0 || state.sold.size >= onSale;
  const picks = index.seats.filter((x) => chosen.has(x.id));
  const total = picks.reduce((sum, x) => sum + (prices[x.tier] ?? 0) + show.fee_paise, 0);
  const needsAgree = show.film.cert === "A" && !agreed;

  return (
    <SafeAreaView style={s.page} edges={["top", "bottom"]}>
      <View style={[s.pad, { paddingBottom: 8, gap: 4 }]}>
        <Text style={st.title} numberOfLines={1}>
          {show.film.title}
        </Text>
        <Text style={s.meta}>
          {`${istDay(show.starts_at)}, ${istTime(show.starts_at)}. ${show.cinema.name}, ${show.screen.name}. ${show.language} ${show.format}`}
        </Text>
      </View>

      {full && !selected.length ? (
        <ScrollView contentContainerStyle={s.pad}>
          <Waitlist showId={show.id} count={count ?? 2} />
          <Button label="Back" kind="quiet" onPress={() => router.back()} />
        </ScrollView>
      ) : count === null || needsAgree ? (
        <ScrollView contentContainerStyle={s.pad}>
          {show.film.cert && show.film.cert !== "U" ? (
            <View style={[s.card, show.film.cert === "A" && { backgroundColor: "#F6E1E1" }]}>
              <Body>{`${show.film.title} is rated ${show.film.cert}. ${certNote(show.film.cert)}.`}</Body>
              {show.film.cert === "A" ? (
                <Chip label={agreed ? "Everyone is 18 or over" : "Everyone in my group is 18 or over"} on={agreed} onPress={() => setAgreed((a) => !a)} />
              ) : null}
            </View>
          ) : null}
          <Text style={s.h2}>How many seats?</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {Array.from({ length: MAX_SEATS }, (_, i) => i + 1).map((k) => (
              <Chip key={k} label={String(k)} on={count === k} disabled={needsAgree} onPress={() => setCount(k)} />
            ))}
          </View>
          {needsAgree ? <Body muted>Confirm the age rating first.</Body> : null}
          <Button label="Back" kind="quiet" onPress={() => router.back()} />
        </ScrollView>
      ) : (
        <>
          <View style={{ flex: 1, paddingHorizontal: 12 }}>
            <SeatMap index={index} lookOf={lookOf} palette={palette} onTap={tap} version={`${state.v}:${selected.join(",")}`} />
          </View>
          <View style={st.legend}>
            {show.tiers.map((t) => (
              <Text key={t.tier_key} style={s.meta}>
                <Text style={{ color: color[palette[t.tier_key] ?? "classic"] }}>{"■ "}</Text>
                {`${t.label} ${rupees(t.price_paise)}`}
              </Text>
            ))}
            <StateLegend />
          </View>
          <View style={st.bar}>
            {note ? (
              <Text style={s.error} accessibilityRole="alert">
                {note}
              </Text>
            ) : null}
            <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
              <View style={{ flex: 1 }}>
                <Text style={st.picked}>{picks.length ? picks.map((x) => x.label).join(", ") : `Tap a seat (${count} together)`}</Text>
                <Text style={s.meta}>
                  {picks.length ? `${rupees(total)} with fees. Held for ${mmss(left)}` : "Pinch to zoom."}
                </Text>
              </View>
              <Chip label={`${count} ${count === 1 ? "seat" : "seats"}`} onPress={() => setCount(null)} />
            </View>
            <Button label="Continue to pay" onPress={proceed} busy={busy && !!picks.length} disabled={!picks.length} />
          </View>
        </>
      )}
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  title: { fontFamily: font.cond, fontSize: 26, color: color.ink },
  legend: { flexDirection: "row", flexWrap: "wrap", gap: 14, paddingHorizontal: 20, paddingTop: 8 },
  bar: { padding: 16, gap: 10, borderTopWidth: 1, borderTopColor: color.line, backgroundColor: color.paper, marginTop: 8 },
  picked: { fontFamily: font.cond, fontSize: 22, color: color.ink },
});
