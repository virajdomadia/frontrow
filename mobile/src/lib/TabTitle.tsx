import { useRouter } from "expo-router";
import type { ReactNode } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useSession } from "./session";
import { color, font } from "./theme";

/** A tab's title with Sign out beside it, so switching role never means finding the first tab. */
export function TabTitle({ title, children }: { title: string; children?: ReactNode }) {
  const router = useRouter();
  const { signOut } = useSession();
  return (
    <View style={st.row}>
      <Text style={st.h1} accessibilityRole="header">
        {title}
      </Text>
      <View style={st.right}>
        {children}
        <Pressable accessibilityRole="button" hitSlop={12} onPress={async () => (await signOut(), router.replace("/sign-in"))}>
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
