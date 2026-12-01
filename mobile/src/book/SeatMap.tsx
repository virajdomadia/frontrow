import { memo, useEffect, useMemo, useRef, useState } from "react";
import { AccessibilityInfo, PanResponder, Platform, Pressable, ScrollView, Text, View, type GestureResponderEvent, type LayoutChangeEvent } from "react-native";
import { hitTest, layoutBox, SEAT, type Box, type SeatIndex, type TierToken } from "../../../web/src/components/seat-map/core.ts";
import { fit, toLayout, type Size } from "../../../web/src/components/seat-map/viewbox.ts";
import { color, font, radius } from "@/lib/theme";
import { Chip, s } from "@/lib/ui";
import { gesture, isTap, type Touch } from "./logic";

export type Look = "free" | "mine" | "held" | "sold" | "off" | "blocked";

const fill = (look: Look, tier: TierToken) =>
  look === "mine" ? color.ink : look === "held" ? color.held : look === "blocked" ? color.paper2 : look === "sold" || look === "off" ? color.plum3 : color[tier];

/**
 * The hall on a phone: the web's seat-map core places the seats and finds the one under a tap;
 * the web's camera maths (viewbox.ts) zoom and pan. One finger pans, two pinch, a still tap
 * picks. The seats are drawn once in layout units; a gesture only moves one transform.
 * With a screen reader on (or "List the seats"), the free seats are listed by row as buttons.
 */
export function SeatMap({ index, lookOf, palette, onTap, version }: { index: SeatIndex; lookOf: (id: string) => Look; palette: Record<string, TierToken>; onTap: (id: string) => void; version: string }) {
  const content = useMemo(() => layoutBox(index.layout), [index]);
  const [view, setView] = useState<Size | null>(null);
  const [box, setBox] = useState<Box | null>(null);
  const [reader, setReader] = useState(false);
  const [listed, setListed] = useState(false);
  const live = useRef({ view, box, content, onTap, index });
  live.current = { view, box, content, onTap, index };
  const start = useRef<{ box: Box; touches: Touch[]; at: number } | null>(null);

  useEffect(() => {
    if (Platform.OS === "web") return; // react-native-web always answers true; the website is the accessible web map
    void AccessibilityInfo.isScreenReaderEnabled().then(setReader);
    const sub = AccessibilityInfo.addEventListener("screenReaderChanged", setReader);
    return () => sub.remove();
  }, []);

  const pan = useMemo(() => {
    const touches = (e: GestureResponderEvent): Touch[] => e.nativeEvent.touches.map((t) => ({ x: t.locationX, y: t.locationY }));
    const begin = (e: GestureResponderEvent) => {
      const { box } = live.current;
      if (box) start.current = { box, touches: touches(e), at: start.current?.at ?? Date.now() };
    };
    return PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: (e) => ((start.current = null), begin(e)),
      onPanResponderMove: (e) => {
        const { view, content } = live.current;
        const now = touches(e);
        if (!start.current || !view || now.length === 0) return;
        if (now.length !== start.current.touches.length) return begin(e); // a finger joined or left
        setBox(gesture(start.current, now, view, content));
      },
      onPanResponderRelease: (e, g) => {
        const { view, box, index, onTap } = live.current;
        const first = start.current;
        start.current = null;
        if (!first || !view || !box || !isTap(g.dx, g.dy, Date.now() - first.at)) return;
        const p = toLayout(box, view, e.nativeEvent.locationX, e.nativeEvent.locationY);
        const id = hitTest(index, p.x, p.y);
        if (id) onTap(id);
      },
    });
  }, []);

  const onLayout = (e: LayoutChangeEvent) => {
    const v = { w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height };
    setView(v);
    setBox(fit(content, v, 12));
  };

  const toggle = (
    <Pressable accessibilityRole="button" hitSlop={10} onPress={() => setListed((x) => !x)} style={{ alignSelf: "flex-end", minHeight: 32, justifyContent: "center" }}>
      <Text style={{ fontSize: 14, color: color.ink2, textDecorationLine: "underline" }}>{listed ? "Show the map" : "List the seats"}</Text>
    </Pressable>
  );
  if (reader || listed)
    return (
      <View style={{ flex: 1, gap: 4 }}>
        {reader ? null : toggle}
        <SeatList index={index} lookOf={lookOf} onTap={onTap} />
      </View>
    );
  const scale = view && box ? view.w / box.w : 0;
  return (
    <View style={{ flex: 1, gap: 4 }}>
    {toggle}
    <View
      style={{ flex: 1, overflow: "hidden", backgroundColor: color.plum2, borderRadius: radius.card, borderWidth: 1, borderColor: color.line }}
      onLayout={onLayout}
      accessibilityLabel="Seat map. Pinch to zoom, drag to move, tap a seat."
      {...pan.panHandlers}
    >
      {box ? (
        <View
          pointerEvents="none"
          style={{
            position: "absolute",
            width: index.layout.width,
            height: index.layout.height,
            transformOrigin: "0 0",
            transform: [{ translateX: -box.x * scale }, { translateY: -box.y * scale }, { scale }],
          }}
        >
          <Seats index={index} lookOf={lookOf} palette={palette} version={version} />
        </View>
      ) : null}
    </View>
    </View>
  );
}

/** What the seat colours other than the tiers mean (the tiers have their own legend). */
export function StateLegend({ blocked }: { blocked?: boolean }) {
  const items: [string, string][] = [
    ["Yours", color.ink],
    ["Held", color.held],
    ["Sold", color.plum3],
    ...(blocked ? ([["Blocked (outlined)", color.amberInk]] as [string, string][]) : []),
  ];
  return items.map(([label, c]) => (
    <Text key={label} style={s.meta}>
      <Text style={{ color: c }}>{"■ "}</Text>
      {label}
    </Text>
  ));
}

/** Redrawn only when a seat changes (`version`), never on a pan or pinch frame. */
const Seats = memo(
  function Seats({ index, lookOf, palette }: { index: SeatIndex; lookOf: (id: string) => Look; palette: Record<string, TierToken>; version: string }) {
    const { stage } = index.layout;
    return (
      <>
        <View style={{ position: "absolute", left: stage.x, top: stage.y - 12, width: stage.w, height: 30, borderRadius: 6, backgroundColor: color.plum3, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ fontFamily: font.condSemi, fontSize: 15, color: color.ink2, letterSpacing: 2 }}>{stage.label.toUpperCase()}</Text>
        </View>
        {index.rows.map((row) =>
          row.ends ? (
            <Text
              key={`${row.section}-${row.label}`}
              style={{ position: "absolute", left: row.ends[0].x - 12, top: row.ends[0].y - 10, width: 24, textAlign: "center", fontFamily: font.condSemi, fontSize: 16, color: color.ink3 }}
            >
              {row.label}
            </Text>
          ) : null,
        )}
        {index.seats.map((seat) => {
          const look = lookOf(seat.id);
          return (
            <View
              key={seat.id}
              style={{
                position: "absolute",
                left: seat.x - SEAT / 2,
                top: seat.y - SEAT / 2,
                width: SEAT,
                height: SEAT,
                borderRadius: 5,
                backgroundColor: fill(look, palette[seat.tier] ?? "classic"),
                opacity: look === "sold" || look === "off" ? 0.7 : 1,
                ...(look === "blocked" ? { borderWidth: 3, borderColor: color.amberInk } : null), // outlined: never mistaken for a tier
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              {look === "mine" ? <Text style={{ color: color.paper, fontSize: 11, fontWeight: "700" }}>{seat.label}</Text> : null}
            </View>
          );
        })}
      </>
    );
  },
  (a, b) => a.version === b.version && a.index === b.index && a.palette === b.palette,
);

/** The screen-reader map: each row's seats as buttons, sold ones left out. */
function SeatList({ index, lookOf, onTap }: { index: SeatIndex; lookOf: (id: string) => Look; onTap: (id: string) => void }) {
  return (
    <ScrollView contentContainerStyle={{ gap: 12, paddingBottom: 12 }}>
      {index.rows.map((row) => {
        const open = row.seats.filter((id) => ["free", "mine", "blocked"].includes(lookOf(id)));
        if (open.length === 0) return null;
        return (
          <View key={`${row.section}-${row.label}`} style={{ gap: 6 }}>
            <Text style={s.label}>Row {row.label}</Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
              {open.map((id) => (
                <Chip key={id} label={index.byId.get(id)?.label ?? id} on={lookOf(id) === "mine"} onPress={() => onTap(id)} />
              ))}
            </View>
          </View>
        );
      })}
    </ScrollView>
  );
}
