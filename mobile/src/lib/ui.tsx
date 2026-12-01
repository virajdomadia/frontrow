import type { ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View, type TextInputProps } from "react-native";
import { color, font, radius } from "./theme";

export function Title({ children }: { children: ReactNode }) {
  return <Text style={s.title} accessibilityRole="header">{children}</Text>;
}

export function Body({ children, muted }: { children: ReactNode; muted?: boolean }) {
  return <Text style={[s.body, muted && { color: color.ink2 }]}>{children}</Text>;
}

export function Button({
  label,
  onPress,
  kind = "primary",
  busy,
  disabled,
}: {
  label: string;
  onPress: () => void;
  kind?: "primary" | "quiet";
  busy?: boolean;
  disabled?: boolean;
}) {
  const off = disabled || busy;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: !!off, busy: !!busy }}
      onPress={off ? undefined : onPress}
      style={({ pressed }) => [
        s.btn,
        kind === "primary" ? s.primary : s.quiet,
        off && { opacity: 0.55 },
        pressed && { transform: [{ scale: 0.98 }] },
      ]}
    >
      {busy ? (
        <ActivityIndicator color={kind === "primary" ? "#fff" : color.ink} />
      ) : (
        <Text style={[s.btnText, kind === "quiet" && { color: color.ink }]}>{label}</Text>
      )}
    </Pressable>
  );
}

export function Field({ label, error, ...props }: TextInputProps & { label: string; error?: string | null }) {
  return (
    <View style={{ gap: 6 }}>
      <Text style={s.label}>{label}</Text>
      <TextInput
        placeholderTextColor={color.ink3}
        style={[s.input, error ? { borderColor: color.red } : null]}
        accessibilityLabel={label}
        {...props}
      />
      {error ? (
        <Text style={s.error} accessibilityRole="alert">
          {error}
        </Text>
      ) : null}
    </View>
  );
}

/** A big number with a label: the door counter and the today board. */
export function Stat({ value, label, tone }: { value: string | number; label: string; tone?: "mint" | "amber" }) {
  const c = tone === "mint" ? color.mintInk : tone === "amber" ? color.amberInk : color.ink;
  return (
    <View style={{ flex: 1 }}>
      <Text style={[s.stat, { color: c }]} numberOfLines={1} adjustsFontSizeToFit>
        {value}
      </Text>
      <Text style={s.statLabel}>{label}</Text>
    </View>
  );
}

/** A choice among a few (show times, languages, seat count). */
export function Chip({ label, on, onPress, disabled }: { label: string; on?: boolean; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: !!on, disabled: !!disabled }}
      onPress={disabled ? undefined : onPress}
      style={({ pressed }) => [s.chip, on && s.chipOn, disabled && { opacity: 0.45 }, pressed && { transform: [{ scale: 0.97 }] }]}
    >
      <Text style={[s.chipText, on && { color: color.oxbloodInk }]}>{label}</Text>
    </Pressable>
  );
}

export const s = StyleSheet.create({
  page: { flex: 1, backgroundColor: color.plum },
  pad: { padding: 20, gap: 16 },
  title: { fontFamily: font.cond, fontSize: 30, color: color.ink, letterSpacing: -0.3 },
  body: { fontSize: 16, lineHeight: 23, color: color.ink },
  label: { fontSize: 14, fontWeight: "600", color: color.ink },
  input: {
    backgroundColor: color.paper,
    borderWidth: 1,
    borderColor: "rgba(42,11,30,0.22)",
    borderRadius: radius.btn,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 17,
    color: color.ink,
  },
  error: { color: color.redInk, fontSize: 14 },
  btn: { minHeight: 50, borderRadius: radius.btn, alignItems: "center", justifyContent: "center", paddingHorizontal: 18 },
  primary: { backgroundColor: color.red },
  quiet: { backgroundColor: "transparent", borderWidth: 1, borderColor: "rgba(42,11,30,0.22)" },
  btnText: { color: "#fff", fontSize: 17, fontWeight: "600" },
  card: { backgroundColor: color.plum2, borderRadius: radius.card, borderWidth: 1, borderColor: color.line, padding: 16, gap: 10 },
  stat: { fontFamily: font.cond, fontSize: 40, lineHeight: 44 },
  statLabel: { fontSize: 13, color: color.ink2 },
  chip: { minHeight: 40, justifyContent: "center", paddingHorizontal: 12, borderRadius: radius.chip, borderWidth: 1, borderColor: "rgba(42,11,30,0.22)", backgroundColor: color.paper },
  chipOn: { backgroundColor: color.oxblood, borderColor: color.oxblood },
  chipText: { fontSize: 15, fontWeight: "600", color: color.ink },
  h2: { fontFamily: font.cond, fontSize: 22, color: color.ink, marginTop: 6 },
  meta: { fontSize: 13, color: color.ink2 },
});
