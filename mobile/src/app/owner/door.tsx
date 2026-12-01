import { CameraView, useCameraPermissions } from "expo-camera";
import * as Haptics from "expo-haptics";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useNetworkState } from "expo-network";
import { useCallback, useEffect, useRef, useState } from "react";
import { Platform, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istTime } from "@/lib/format";
import { Qr } from "@/lib/Qr";
import { useSession } from "@/lib/session";
import { TabTitle } from "@/lib/TabTitle";
import { color, font, radius } from "@/lib/theme";
import { nextShow, useToday } from "@/lib/today";
import { Body, Button, Field, s, Stat } from "@/lib/ui";
import { counts, decide, tokenHash, type LocalScan, type SignedList } from "@/scan/core";
import { addScan, forgetScans, loadList, newScanId, saveList, savedShows, SCAN_LIST_KEY, scansFor, setAdmitted, type Saved } from "@/scan/store";
import { syncNow } from "@/scan/sync";

type CheckInResult = Schemas["CheckInResult"];
type FlaggedScan = Schemas["FlaggedScan"];
type DemoDoor = Schemas["DemoDoor"];
type Tone = "ok" | "warn" | "bad";
type Banner = { tone: Tone; title: string; detail?: string };
type ShowChoice = { id: string; starts_at: string; label: string; film: string };

const SAME_CODE_MS = 3000; // the camera reports one QR many times a second
const HOLD_MS = { ok: 900, warn: 1800, bad: 1800 }; // how long a result stays before the next scan
const REFRESH_MS = 20_000;
const CHECKIN_TIMEOUT_MS = 3000; // no answer by then: decide from the offline list, the queue at the door keeps moving

/**
 * The door. Online, each scan asks the server (`POST /checkin`). Offline, or when a request
 * can't get through, the phone decides from the show's signed scan list and queues the scan as
 * pending; the queue syncs when the network is back and the server confirms or flags each scan.
 */
export default function Door() {
  const router = useRouter();
  const params = useLocalSearchParams<{ show?: string }>();
  const { token, me } = useSession();
  const isDemo = !!me?.is_demo;
  const [demo, setDemo] = useState<DemoDoor | null>(null);
  const { data } = useToday();
  const net = useNetworkState();
  const [permission, requestPermission] = useCameraPermissions();
  const [focused, setFocused] = useState(false);
  const [showId, setShowId] = useState<string | undefined>(params.show);
  const [banner, setBanner] = useState<Banner | null>(null);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [mine, setMine] = useState<LocalScan[]>([]);
  const [live, setLive] = useState<{ admitted: number; sold: number } | null>(null);
  const [flagged, setFlagged] = useState<FlaggedScan[] | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [listNote, setListNote] = useState<string | null>(null);
  const [offlineShows, setOfflineShows] = useState<ShowChoice[]>([]);
  const [typed, setTyped] = useState("");
  const busy = useRef(false);
  const last = useRef({ data: "", at: 0 });

  const online = net.isConnected !== false && !unreachable;

  useFocusEffect(useCallback(() => (setFocused(true), () => setFocused(false)), []));
  useEffect(() => setShowId((id) => params.show ?? id), [params.show]);
  useEffect(() => {
    if (!showId && data && !isDemo) setShowId(nextShow(data.shows)?.id);
  }, [data, showId, isDemo]);

  // The demo owner can't scan real tickets: it gets the demo door, a sandbox show with demo
  // tickets (shared by every visitor, reset after 15 idle minutes or on Reset).
  const openDemo = useCallback(
    async (reset = false) => {
      try {
        const d = await call<DemoDoor>(`/demo/door${reset ? "?reset=true" : ""}`, { token, body: {} });
        if (reset) await forgetScans(d.show.id);
        setDemo(d);
        setShowId(d.show.id);
        if (reset) setBanner({ tone: "ok", title: "Demo door reset", detail: "Every demo ticket can be let in again." });
      } catch (e) {
        if (e instanceof ApiError && e.status === 0) setUnreachable(true);
      }
    },
    [token],
  );
  useEffect(() => {
    if (isDemo) void openDemo();
  }, [isDemo, openDemo]);
  useEffect(() => {
    if (net.isConnected) setUnreachable(false); // try the server again once the phone reconnects
  }, [net.isConnected]);
  useEffect(() => {
    if (data) return;
    void savedShows().then((list) => {
      setOfflineShows(list.map((x) => ({ id: x.id, starts_at: x.starts_at, label: x.screen, film: x.film })));
      setShowId((id) => id ?? list.find((x) => Date.parse(x.starts_at) > Date.now() - 3 * 3600_000)?.id);
    });
  }, [data]);

  const reload = useCallback(async (id: string) => {
    setSaved(await loadList(id));
    setMine(await scansFor(id));
  }, []);

  /** Online: fetch a fresh list, send the queue, read the flagged list. Offline: local only. */
  const refresh = useCallback(async () => {
    if (!showId) return;
    await reload(showId);
    // Retry whenever the phone says it has a network: venue wifi with no internet looks
    // "connected", so only a request that gets through clears `unreachable`.
    if (net.isConnected === false) return;
    try {
      const signed = await call<SignedList>(`/owner/shows/${showId}/scan-list`, { token });
      setListNote(
        !SCAN_LIST_KEY
          ? "Offline scanning is off in this build: it has no scan-list key."
          : (await saveList(showId, signed, null))
          ? null
          : "The scan list didn't verify, so it wasn't saved.",
      );
      await syncNow(token);
      const f = await call<Schemas["Flagged"]>(`/owner/shows/${showId}/flagged`, { token });
      await setAdmitted(showId, f.admitted);
      setFlagged(f.flagged);
      setLive({ admitted: f.admitted, sold: f.sold });
      setUnreachable(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) setUnreachable(true);
      else if (e instanceof ApiError) setListNote(e.message);
    }
    await reload(showId);
  }, [showId, net.isConnected, token, reload]);

  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  useEffect(() => {
    setFlagged(null);
    setLive(null);
    void refreshRef.current();
  }, [showId]);
  useEffect(() => {
    if (online) void refreshRef.current(); // back online: send the queue at once
  }, [online]);
  useFocusEffect(
    useCallback(() => {
      const t = setInterval(() => void refreshRef.current(), REFRESH_MS);
      return () => clearInterval(t);
    }, []),
  );

  const offlineScan = useCallback(
    async (code: string): Promise<{ tone: Tone; banner: Banner }> => {
      if (!showId || !saved)
        return { tone: "bad", banner: { tone: "bad", title: "No offline list", detail: "Connect once before the doors open to save this show's list." } };
      const now = new Date();
      const d = decide(saved.list, mine, code, now);
      if (d.result === "accept") {
        const scan: LocalScan = {
          client_scan_id: newScanId(),
          show_id: showId,
          ticket_id: d.ticket.id,
          seat: d.ticket.seat,
          name: d.ticket.name,
          scanned_at: now.toISOString(),
          status: "pending",
        };
        await addScan(scan);
        setMine((m) => [...m, scan]);
        // Amber, never the confirmed green: another phone may have let this ticket in too.
        return { tone: "ok", banner: { tone: "warn", title: `Let in (pending): ${d.ticket.seat}`, detail: `${d.ticket.name}. Offline: confirmed when it syncs` } };
      }
      if (d.result === "used_here")
        return { tone: "bad", banner: { tone: "bad", title: `Already scanned on this phone at ${istTime(d.at)}`, detail: d.ticket.seat } };
      if (d.result === "already_in") return { tone: "warn", banner: { tone: "warn", title: `Already checked in at ${istTime(d.at)}`, detail: d.ticket.seat } };
      if (d.result === "list_expired") return { tone: "bad", banner: { tone: "bad", title: "This show's list has expired" } };
      return { tone: "bad", banner: { tone: "bad", title: "Not on this show's list", detail: "Another show's ticket, or not a Frontrow ticket." } };
    },
    [showId, saved, mine],
  );

  const scan = useCallback(
    async (code: string) => {
      const now = Date.now();
      if (!showId || busy.current || !code) return;
      if (code === last.current.data && now - last.current.at < SAME_CODE_MS) return;
      busy.current = true;
      last.current = { data: code, at: now };
      let out: { tone: Tone; banner: Banner } | null = null;
      if (online) {
        try {
          const r = await call<CheckInResult>("/checkin", { token, body: { token: code, show_id: showId }, timeoutMs: CHECKIN_TIMEOUT_MS });
          setLive({ admitted: r.admitted, sold: r.sold });
          const tone: Tone = r.result === "valid" ? "ok" : r.result === "used" ? "warn" : "bad";
          if (r.result === "valid") {
            // Kept as confirmed so this phone still blocks a rescan after it goes offline.
            const t = saved?.list.tickets.find((x) => x.h === tokenHash(code));
            if (t) {
              const local: LocalScan = {
                client_scan_id: newScanId(),
                show_id: showId,
                ticket_id: t.id,
                seat: t.seat,
                name: t.name,
                scanned_at: new Date().toISOString(),
                status: "confirmed",
              };
              await addScan(local);
              setMine((m) => [...m, local]);
            }
            await setAdmitted(showId, r.admitted);
          }
          const who = [r.seat, r.name].filter(Boolean).join(", ");
          out = {
            tone,
            banner: { tone, title: r.result === "valid" ? `Let in${r.seat ? `: ${r.seat}` : ""}` : r.message, detail: r.result === "valid" ? r.name ?? undefined : who || undefined },
          };
        } catch (e) {
          if (e instanceof ApiError && e.status === 0) setUnreachable(true);
          else out = { tone: "bad", banner: { tone: "bad", title: e instanceof ApiError ? e.message : "Couldn't check that ticket" } };
        }
      }
      out ??= await offlineScan(code); // offline, or the request couldn't get through
      setBanner(out.banner);
      void Haptics.notificationAsync(
        out.tone === "ok" ? Haptics.NotificationFeedbackType.Success : out.tone === "warn" ? Haptics.NotificationFeedbackType.Warning : Haptics.NotificationFeedbackType.Error,
      ).catch(() => undefined);
      const tone = out.tone;
      setTimeout(() => (busy.current = false), HOLD_MS[tone]);
    },
    [showId, token, online, saved, offlineScan],
  );

  const choices: ShowChoice[] = isDemo
    ? demo
      ? [{ id: demo.show.id, starts_at: demo.show.starts_at, label: "Demo door", film: demo.show.film }]
      : offlineShows
    : data
    ? data.shows.filter((x) => x.status === "scheduled").map((x) => ({ id: x.id, starts_at: x.starts_at, label: x.screen_name, film: x.film.title }))
    : offlineShows;
  const chosen = choices.find((x) => x.id === showId);
  const c = saved ? counts(saved.list, mine, Math.max(saved.admitted ?? 0, live?.admitted ?? 0)) : null;
  const shownFlags =
    flagged?.map((f) => ({
      key: f.client_scan_id,
      seat: f.seat,
      title: f.status === "rejected" ? "Ticket no longer valid" : `Scanned twice. First in at ${f.first_in_at ? istTime(f.first_in_at) : "?"}`,
      detail: `${f.name ? `${f.name}, ` : ""}${f.device} at ${istTime(f.scanned_at)}`,
    })) ??
    mine
      .filter((m) => m.status === "duplicate_flagged" || m.status === "rejected")
      .map((m) => ({
        key: m.client_scan_id,
        seat: m.seat as string | null,
        title: m.status === "rejected" ? "Ticket no longer valid" : "Scanned twice",
        detail: `${m.name}, this phone at ${istTime(m.scanned_at)}`,
      }));

  return (
    <SafeAreaView style={s.page} edges={["top"]}>
      <ScrollView contentContainerStyle={[s.pad, { paddingBottom: 32 }]} keyboardShouldPersistTaps="handled">
        <TabTitle title="Door">
          <View style={[st.pill, { backgroundColor: online ? "#DDEFE8" : "#F6E3CF" }]}>
            <Text style={[st.pillText, { color: online ? color.mintInk : color.amberInk }]}>{online ? "Online" : "Offline"}</Text>
          </View>
        </TabTitle>
        {chosen ? <Text style={st.showLine}>{`${chosen.film}, ${istTime(chosen.starts_at)}`}</Text> : null}

        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
          {choices.map((x) => (
            <Pressable
              key={x.id}
              accessibilityRole="button"
              accessibilityState={{ selected: x.id === showId }}
              onPress={() => (setShowId(x.id), router.setParams({ show: x.id }))}
              style={[st.chip, x.id === showId && st.chipOn]}
            >
              <Text style={[st.chipText, x.id === showId && { color: color.oxbloodInk }]}>
                {istTime(x.starts_at)} {x.label}
              </Text>
            </Pressable>
          ))}
        </ScrollView>

        <View style={s.card} accessibilityLiveRegion="polite">
          <View style={{ flexDirection: "row" }}>
            <Stat value={c?.confirmed ?? live?.admitted ?? "-"} label="in, confirmed" tone="mint" />
            <Stat value={c?.pending ?? 0} label="pending sync" tone={c?.pending ? "amber" : undefined} />
            <Stat value={c?.sold ?? live?.sold ?? "-"} label="sold" />
          </View>
          <Text style={st.meta}>
            {saved ? `Offline list saved at ${istTime(saved.fetchedAt)}, ${saved.list.tickets.length} tickets.` : "No offline list saved for this show yet."}
            {listNote ? ` ${listNote}` : ""}
          </Text>
          {c?.pending ? <Button label="Sync now" kind="quiet" disabled={net.isConnected === false} onPress={() => void refresh()} /> : null}
        </View>

        {isDemo && demo ? (
          <View style={s.card}>
            <Text style={st.h2}>Demo tickets</Text>
            <Body muted>
              Scan these QR codes with a second phone running the app, or tap Scan to send one through the same check. Try one twice, or turn on airplane mode first.
            </Body>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 12 }}>
              {demo.tickets.map((t) => (
                <View key={t.seat} style={st.demoTicket}>
                  <Text style={st.flagSeat}>{t.seat}</Text>
                  <Qr value={t.qr_token} size={132} />
                  <Button label="Scan" kind="quiet" onPress={() => ((last.current = { data: "", at: 0 }), void scan(t.qr_token))} />
                </View>
              ))}
            </ScrollView>
            {banner ? (
              <View style={[st.banner, { borderRadius: 6, backgroundColor: banner.tone === "ok" ? color.mintInk : banner.tone === "warn" ? color.amberInk : color.red }]}>
                <Text style={st.bannerTitle}>{banner.title}</Text>
                {banner.detail ? <Text style={st.bannerDetail}>{banner.detail}</Text> : null}
              </View>
            ) : null}
            <Button label="Reset the demo door" kind="quiet" onPress={() => void openDemo(true).then(() => refresh())} />
          </View>
        ) : null}

        <View style={st.camera}>
          {!showId ? (
            <View style={st.cameraNote}>
              <Body>No show left today. Pick one above.</Body>
            </View>
          ) : !permission ? null : !permission.granted ? (
            <View style={st.cameraNote}>
              <Body>The camera reads the QR on each ticket.</Body>
              <Button label="Allow the camera" onPress={requestPermission} />
            </View>
          ) : focused ? (
            <CameraView style={StyleSheet.absoluteFill} facing="back" barcodeScannerSettings={{ barcodeTypes: ["qr"] }} onBarcodeScanned={({ data: code }) => void scan(code)} />
          ) : null}
          {banner ? (
            <View
              style={[st.banner, { backgroundColor: banner.tone === "ok" ? color.mintInk : banner.tone === "warn" ? color.amberInk : color.red }]}
              accessibilityLiveRegion="assertive"
            >
              <Text style={st.bannerTitle}>{banner.title}</Text>
              {banner.detail ? <Text style={st.bannerDetail}>{banner.detail}</Text> : null}
            </View>
          ) : null}
        </View>

        <Field
          label={Platform.OS === "web" ? "Paste a ticket code" : "No camera? Type or paste the code"}
          value={typed}
          onChangeText={setTyped}
          autoCapitalize="none"
          autoCorrect={false}
          returnKeyType="go"
          onSubmitEditing={() => ((last.current = { data: "", at: 0 }), void scan(typed.trim()), setTyped(""))}
        />

        <Text style={st.h2}>Flagged</Text>
        {shownFlags.length === 0 ? (
          <Body muted>Nothing flagged. A ticket let in by two phones while offline shows up here after they sync.</Body>
        ) : (
          shownFlags.map((f) => (
            <View key={f.key} style={st.flag}>
              <Text style={st.flagSeat}>{f.seat ?? "?"}</Text>
              <View style={{ flex: 1 }}>
                <Body>{f.title}</Body>
                <Text style={st.meta}>{f.detail}</Text>
              </View>
            </View>
          ))
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  h2: { fontFamily: font.cond, fontSize: 22, color: color.ink, marginTop: 6 },
  pill: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.chip },
  pillText: { fontSize: 14, fontWeight: "700" },
  showLine: { fontSize: 15, color: color.ink2, marginTop: -8 },
  chip: { paddingHorizontal: 12, paddingVertical: 8, borderRadius: radius.chip, borderWidth: 1, borderColor: "rgba(42,11,30,0.22)" },
  chipOn: { backgroundColor: color.oxblood, borderColor: color.oxblood },
  chipText: { fontSize: 14, fontWeight: "600", color: color.ink },
  meta: { fontSize: 13, color: color.ink2 },
  camera: { aspectRatio: 1, borderRadius: radius.card, overflow: "hidden", backgroundColor: color.ink, justifyContent: "flex-end" },
  cameraNote: { position: "absolute", top: 0, left: 0, right: 0, bottom: 0, backgroundColor: color.plum2, padding: 20, gap: 12, justifyContent: "center" },
  banner: { padding: 16, gap: 2 },
  bannerTitle: { fontFamily: font.cond, fontSize: 28, color: "#fff" },
  bannerDetail: { fontSize: 15, color: "#fff" },
  flag: { flexDirection: "row", gap: 12, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: color.line },
  flagSeat: { fontFamily: font.cond, fontSize: 24, color: color.red, width: 48 },
  demoTicket: { alignItems: "center", gap: 6, width: 148 },
});
