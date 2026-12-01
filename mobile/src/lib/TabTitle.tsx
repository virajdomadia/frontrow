import { useRouter } from "expo-router";
import type { ReactNode } from "react";
import { Alert, Platform, Pressable, StyleSheet, Text, View } from "react-native";
import { useSession } from "./session";
import { color, font } from "./theme";

/**
 * Sign out, unless door scans haven't synced: then say so, and offer a confirmed discard.
 */
export function useSignOut(): () => Promise<void> {
  const router = useRouter();
  const { signOut } = useSession();
  return async () => {
    const blocked = await signOut();
    if (!blocked) return router.replace("/sign-in");
    const discard = `Sign out anyway and discard ${blocked.pending} ${blocked.pending === 1 ? "scan" : "scans"}`;
    const go = async () => (await signOut({ discardScans: true }), router.replace("/sign-in"));
    if (Platform.OS === "web") {
      if (globalThis.confirm(`${blocked.message}

${discard}?`)) await go();
      return;
    }
    Alert.alert("Scans not synced", blocked.message, [
      { text: "Stay signed in", style: "cancel" },
      { text: discard, style: "destructive", onPress: () => void go() },
    ]);
  };
}

/** A tab's title with Sign out beside it, so switching role never means finding the first tab. */
export function TabTitle({ title, children }: { title: string; children?: ReactNode }) {
  const signOut = useSignOut();
  return (
    <View style={st.row}>
      <Text style={st.h1} accessibilityRole="header">
        {title}
      </Text>
      <View style={st.right}>
        {children}
        <Pressable accessibilityRole="button" hitSlop={12} onPress={() => void signOut()}>
          <Text style={st.out}>Sign out</Text>
        </Pressable>
      </View>
    </View>
  );
}

const st = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12 },
  right: { flexDirection: "row", alignItems: "center", gap: 14 },
  h1: { fontFamily: font.cond, fontSize: 30, color: color.ink, flexShrink: 1 },
  out: { fontSize: 15, color: color.ink2, textDecorationLine: "underline" },
});
