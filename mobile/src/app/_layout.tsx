import { BarlowCondensed_600SemiBold, BarlowCondensed_700Bold, useFonts } from "@expo-google-fonts/barlow-condensed";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { ActivityIndicator, View } from "react-native";
import { SessionProvider, useSession } from "@/lib/session";
import { color } from "@/lib/theme";

/** Nothing renders until the saved session is read, so a deep link never calls the api unsigned. */
function Screens() {
  const { ready } = useSession();
  if (!ready)
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: color.oxblood }}>
        <ActivityIndicator color={color.oxbloodInk} />
      </View>
    );
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: color.plum } }} />;
}

export default function RootLayout() {
  const [loaded] = useFonts({ BarlowCondensed_600SemiBold, BarlowCondensed_700Bold });
  if (!loaded) return null;
  return (
    <SessionProvider>
      <StatusBar style="light" />
      <Screens />
    </SessionProvider>
  );
}
