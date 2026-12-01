import { CameraView, useCameraPermissions } from "expo-camera";
import * as Haptics from "expo-haptics";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { Platform, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, call, type Schemas } from "@/lib/api";
import { istTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { color, font, radius } from "@/lib/theme";
import { nextShow, useToday } from "@/lib/today";
import { Body, Button, Field, s, Stat } from "@/lib/ui";

type CheckInResult = Schemas["CheckInResult"];
type Tone = "ok" | "warn" | "bad";
type Banner = { tone: Tone; title: string; detail?: string };

const SAME_CODE_MS = 3000; // the camera reports one QR many times a second
const HOLD_MS = { ok: 900, warn: 1800, bad: 1800 }; // how long a result stays before the next scan

/** The door: point the camera at a ticket; a buzz and a colour say let them in or not. */
export default function Door() {
  const router = useRouter();
  const params = useLocalSearchParams<{ show?: string }>();
  const { token } = useSession();
  const { data } = useToday();
  const [permission, requestPermission] = useCameraPermissions();
  const [focused, setFocused] = useState(false);
  const [showId, setShowId] = useState<string | undefined>(params.show);
  const [banner, setBanner] = useState<Banner | null>(null);
  const [count, setCount] = useState<{ admitted: number; sold: number } | null>(null);
  const [typed, setTyped] = useState("");
  const busy = useRef(false);
  const last = useRef({ data: "", at: 0 });

  useFocusEffect(useCallback(() => (setFocused(true), () => setFocused(false)), []));
  useEffect(() => setShowId((id) => params.show ?? id), [params.show]);
  useEffect(() => {
    if (!showId && data) setShowId(nextShow(data.shows)?.id);
  }, [data, showId]);

  const show = data?.shows.find((x) => x.id === showId);
  useEffect(() => {
    if (show) setCount({ admitted: show.checked_in, sold: show.sold });
  }, [show?.id]);

  const scan = useCallback(
    async (code: string) => {
      const now = Date.now();
      if (!showId || busy.current) return;
      if (code === last.current.data && now - last.current.at < SAME_CODE_MS) return;
      busy.current = true;
      last.current = { data: code, at: now };
      let tone: Tone = "bad";
      try {
        const r = await call<CheckInResult>("/checkin", { token, body: { token: code, show_id: showId } });
        setCount({ admitted: r.admitted, sold: r.sold });
        tone = r.result === "valid" ? "ok" : r.result === "used" ? "warn" : "bad";
        const who = [r.seat, r.name].filter(Boolean).join(", ");
        setBanner({ tone, title: r.result === "valid" ? `Let in${r.seat ? `: ${r.seat}` : ""}` : r.message, detail: r.result === "valid" ? r.name ?? undefined : who || undefined });
      } catch (e) {
        setBanner({ tone: "bad", title: e instanceof ApiError ? e.message : "Couldn't check that ticket" });
      }
      void Haptics.notificationAsync(
        tone === "ok" ? Haptics.NotificationFeedbackType.Success : tone === "warn" ? Haptics.NotificationFeedbackType.Warning : Haptics.NotificationFeedbackType.Error,
      ).catch(() => undefined);
      setTimeout(() => (busy.current = false), HOLD_MS[tone]);
    },
    [showId, token],
  );

  const shows = data?.shows.filter((x) => x.status === "scheduled") ?? [];

  return (
    <SafeAreaView style={s.page} edges={["top"]}>
      <ScrollView contentContainerStyle={[s.pad, { paddingBottom: 32 }]} keyboardShouldPersistTaps="handled">
        <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between" }}>
          <Text style={st.h1}>Door</Text>
          {show ? <Text style={st.showLine}>{`${show.film.title}, ${istTime(show.starts_at)}`}</Text> : null}
        </View>

        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
          {shows.map((x) => (
            <Pressable
              key={x.id}
              accessibilityRole="button"
              accessibilityState={{ selected: x.id === showId }}
              onPress={() => (setShowId(x.id), router.setParams({ show: x.id }))}
              style={[st.chip, x.id === showId && st.chipOn]}
            >
              <Text style={[st.chipText, x.id === showId && { color: color.oxbloodInk }]}>
                {istTime(x.starts_at)} {x.screen_name}
              </Text>
            </Pressable>
          ))}
        </ScrollView>

        <View style={[s.card, { flexDirection: "row" }]} accessibilityLiveRegion="polite">
          <Stat value={count?.admitted ?? "-"} label="in" tone="mint" />
          <Stat value={count?.sold ?? "-"} label="sold" />
        </View>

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
            <CameraView
              style={StyleSheet.absoluteFill}
              facing="back"
              barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
              onBarcodeScanned={({ data: code }) => void scan(code)}
            />
          ) : null}
          {banner ? (
            <View style={[st.banner, { backgroundColor: banner.tone === "ok" ? color.mintInk : banner.tone === "warn" ? color.amberInk : color.red }]} accessibilityLiveRegion="assertive">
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
          onSubmitEditing={() => (void scan(typed.trim()), setTyped(""))}
        />
      </ScrollView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  h1: { fontFamily: font.cond, fontSize: 30, color: color.ink },
  showLine: { flexShrink: 1, marginLeft: 12, textAlign: "right", fontSize: 14, color: color.ink2 },
  chip: { paddingHorizontal: 12, paddingVertical: 8, borderRadius: radius.chip, borderWidth: 1, borderColor: "rgba(42,11,30,0.22)" },
  chipOn: { backgroundColor: color.oxblood, borderColor: color.oxblood },
  chipText: { fontSize: 14, fontWeight: "600", color: color.ink },
  camera: { aspectRatio: 1, borderRadius: radius.card, overflow: "hidden", backgroundColor: color.ink, justifyContent: "flex-end" },
  cameraNote: { position: "absolute", top: 0, left: 0, right: 0, bottom: 0, backgroundColor: color.plum2, padding: 20, gap: 12, justifyContent: "center" },
  banner: { padding: 16, gap: 2 },
  bannerTitle: { fontFamily: font.cond, fontSize: 28, color: "#fff" },
  bannerDetail: { fontSize: 15, color: "#fff" },
});
