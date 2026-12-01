import { BarlowCondensed_600SemiBold, BarlowCondensed_700Bold, useFonts } from "@expo-google-fonts/barlow-condensed";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { SessionProvider } from "@/lib/session";
import { color } from "@/lib/theme";

export default function RootLayout() {
  const [loaded] = useFonts({ BarlowCondensed_600SemiBold, BarlowCondensed_700Bold });
  if (!loaded) return null;
  return (
    <SessionProvider>
      <StatusBar style="light" />
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: color.plum } }} />
    </SessionProvider>
  );
}
