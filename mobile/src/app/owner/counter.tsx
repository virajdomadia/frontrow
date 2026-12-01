import * as Crypto from "expo-crypto";
import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { fromSnapshot, indexLayout, statusOf, tierPalette, type Layout, type SeatSnapshot, type SeatState } from "../../../../web/src/components/seat-map/core.ts";
import { tillKey, type Till } from "@/book/logic";
import { SeatMap, StateLegend, type Look } from "@/book/SeatMap";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istTime, rupees } from "@/lib/format";
import { Qr } from "@/lib/Qr";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { nextShow, useToday, useTomorrow } from "@/lib/today";
import { Body, Button, Chip, s } from "@/lib/ui";
import { TabTitle } from "@/lib/TabTitle";

const MAX_SALE = 10;
const REASONS = [
  { key: "broken", label: "Broken" },
  { key: "staff", label: "Staff" },
  { key: "guests", label: "Guests" },
] as const;

/**
 * The box office on the phone (M5): pick seats on the owner's live map, then sell them for cash
 * (tickets with QR codes at once) or take them off sale (broken, staff, guests). Tapping a
 * blocked seat picks it to put back on sale. The same api and rules as the website's show floor.
 */
export default function Counter() {
  const { token } = useSession();
  const { data, load } = useToday();
  const [showId, setShowId] = useState<string | undefined>();
  const [layout, setLayout] = useState<Layout | null>(null);
  const [state, setState] = useState<SeatState | null>(null);
  const [mode, setMode] = useState<"sell" | "block">("sell");
  const [reason, setReason] = useState<(typeof REASONS)[number]["key"]>("broken");
  const [picked, setPicked] = useState<string[]>([]);
  const [receipt, setReceipt] = useState<Schemas["TicketBundle"] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const till = useRef<Till>(null);

  const left = (data?.shows ?? []).filter((x) => x.status === "scheduled" && Date.parse(x.starts_at) > Date.now());
  const tomorrow = useTomorrow(!!data && left.length === 0);
  const shows = left.length ? left : tomorrow ?? [];
  const show = shows.find((x) => x.id === showId);
  useEffect(() => {
    if (!showId && data) setShowId(nextShow(shows)?.id);
  }, [data, showId, shows]);

  const refresh = useCallback(async () => {
    if (!showId) return;
    try {
      setState(fromSnapshot(await call<SeatSnapshot>(`/owner/shows/${showId}/seats`, { token })));
    } catch {
      // the next poll tries again
    }
  }, [showId, token]);
  useEffect(() => {
    setPicked([]);
    setState(null);
    setLayout(null);
    if (show) void call<Layout>(`/screens/${show.screen_id}/layout`).then(setLayout, () => setNote("Couldn't load the hall."));
    // keyed on the show id only: the board refreshing every 15 s must not reload the hall
  }, [showId]);
  useFocusEffect(
    useCallback(() => {
      void refresh();
      const t = setInterval(() => void refresh(), 5000);
      return () => clearInterval(t);
    }, [refresh]),
  );

  const index = useMemo(() => (layout ? indexLayout(layout) : null), [layout]);
  const palette = useMemo(() => tierPalette(layout?.tiers ?? [], show?.prices), [layout, show]);
  const lookOf = useCallback(
    (id: string): Look => {
      if (picked.includes(id)) return "mine";
      if (!state) return "off";
      if (state.blocked.has(id)) return "blocked";
      const st = statusOf(state, id);
      return st === "mine" ? "free" : st;
    },
    [picked, state],
  );
  const name = useCallback((id: string) => index?.byId.get(id)?.label ?? "A seat", [index]);

  const tap = useCallback(
    (id: string) => {
      if (!state) return;
      const blocked = state.blocked.has(id);
      const st = statusOf(state, id);
      if (mode === "sell" && blocked) return setNote(`${name(id)} is blocked. Switch to Block to put it back on sale.`);
      if (!blocked && st !== "free" && st !== "mine") return setNote(`${name(id)} is ${st === "sold" ? "sold" : "held by a customer"}.`);
      if (mode === "sell" && !picked.includes(id) && picked.length >= MAX_SALE) return setNote(`Up to ${MAX_SALE} seats per sale.`);
      setNote(null);
      setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
    },
    [mode, name, picked, state],
  );

  async function sell() {
    till.current = tillKey(till.current, picked, () => Crypto.randomUUID().replaceAll("-", ""));
    setBusy(true);
    try {
      const bundle = await call<Schemas["TicketBundle"]>(`/owner/shows/${showId}/counter-orders`, { token, body: { seat_ids: picked, idempotency_key: till.current.key } });
      till.current = null;
      setReceipt(bundle);
      setNote(`${bundle.tickets.map((t) => t.label).join(", ")} sold at the counter.`);
      setPicked([]);
    } catch (e) {
      // A definite "no" ends this sale; no answer may still have sold, so the key stays for a retry.
      if (e instanceof ApiError && e.status >= 400 && e.status < 500) till.current = null;
      setNote(e instanceof ApiError && e.status ? e.message : "No answer. Tap Sell again: the same sale can't be charged twice.");
    } finally {
      setBusy(false);
      void refresh();
      void load(); // the board's sold and blocked counts
    }
  }

  async function blocks(method: "POST" | "DELETE", ids: string[]) {
    setBusy(true);
    try {
      await call(`/owner/shows/${showId}/blocks`, { method, token, body: method === "POST" ? { seat_ids: ids, reason } : { seat_ids: ids } });
      setNote(`${ids.map(name).join(", ")} ${method === "POST" ? "blocked" : "back on sale"}.`);
      setPicked([]);
    } catch (e) {
      setNote(e instanceof ApiError ? e.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
      void refresh();
      void load(); // the board's sold and blocked counts
    }
  }

  const toBlock = picked.filter((id) => !state?.blocked.has(id));
  const toFree = picked.filter((id) => state?.blocked.has(id));
  const total = picked.reduce((a, id) => a + (show?.prices?.[index?.byId.get(id)?.tier ?? ""] ?? 0), 0);

  if (receipt)
    return (
      <SafeAreaView style={s.page} edges={["top"]}>
        <ScrollView contentContainerStyle={s.pad}>
          <Text style={st.h1}>Sold</Text>
          <Body>{`${receipt.order.show.film.title}, ${istTime(receipt.order.show.starts_at)}. Paid in cash, ${rupees(receipt.order.total_paise)}.`}</Body>
          {receipt.tickets.map((t) => (
            <View key={t.id} style={[s.card, { alignItems: "center" }]}>
              <Text style={st.seat}>{t.label}</Text>
              <Qr value={t.qr_token} size={220} />
            </View>
          ))}
          <Button label="Next sale" onPress={() => setReceipt(null)} />
        </ScrollView>
      </SafeAreaView>
    );

  return (
    <SafeAreaView style={s.page} edges={["top"]}>
      <View style={[s.pad, { paddingBottom: 8, gap: 10 }]}>
        <TabTitle title="Counter" />
        {tomorrow?.length ? <Text style={s.meta}>Nothing left to sell today. Tomorrow's shows:</Text> : null}
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
          {shows.map((x) => (
            <Chip key={x.id} label={`${istTime(x.starts_at)} ${x.screen_name}`} on={x.id === showId} onPress={() => setShowId(x.id)} />
          ))}
        </ScrollView>
        {show ? <Text style={s.meta}>{`${show.film.title}. ${show.sold} sold, ${show.blocked} blocked, ${show.seat_count - show.sold - show.blocked} left`}</Text> : null}
        <View style={{ flexDirection: "row", gap: 8 }} accessibilityRole="radiogroup">
          <Chip label="Sell" on={mode === "sell"} onPress={() => (setMode("sell"), setPicked([]))} />
          <Chip label="Block seats" on={mode === "block"} onPress={() => (setMode("block"), setPicked([]))} />
        </View>
      </View>
      {!data ? (
        <Body muted>Loading today...</Body>
      ) : !show ? (
        <View style={s.pad}>
          <Body muted>No show left to sell today or tomorrow. Schedule shows on the website.</Body>
        </View>
      ) : index && state ? (
        <>
          <View style={{ flex: 1, paddingHorizontal: 12 }}>
            <SeatMap index={index} lookOf={lookOf} palette={palette} onTap={tap} version={`${state.v}:${picked.join(",")}:${state.blocked.size}`} />
          </View>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 14, paddingHorizontal: 20, paddingTop: 6 }}>
            <StateLegend blocked />
          </View>
        </>
      ) : (
        <View style={s.pad}>
          <Body muted>Loading the hall...</Body>
        </View>
      )}
      <View style={st.bar}>
        {note ? (
          <Text style={s.meta} accessibilityLiveRegion="polite">
            {note}
          </Text>
        ) : null}
        {mode === "sell" ? (
          <Button label={picked.length ? `Sell ${picked.length} for ${rupees(total)} cash` : "Tap seats to sell"} busy={busy} disabled={!picked.length} onPress={sell} />
        ) : (
          <>
            <View style={{ flexDirection: "row", gap: 8 }}>
              {REASONS.map((r) => (
                <Chip key={r.key} label={r.label} on={reason === r.key} onPress={() => setReason(r.key)} />
              ))}
            </View>
            {toFree.length ? <Button label={`Put ${toFree.length} back on sale`} kind="quiet" busy={busy} onPress={() => blocks("DELETE", toFree)} /> : null}
            <Button label={toBlock.length ? `Block ${toBlock.length}` : "Tap seats to block or unblock"} busy={busy} disabled={!toBlock.length} onPress={() => blocks("POST", toBlock)} />
          </>
        )}
      </View>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  h1: { fontFamily: font.cond, fontSize: 30, color: color.ink },
  seat: { fontFamily: font.cond, fontSize: 32, color: color.oxblood },
  bar: { padding: 16, gap: 10, borderTopWidth: 1, borderTopColor: color.line, backgroundColor: color.paper, marginTop: 8 },
});
