import { BarlowCondensed_600SemiBold, BarlowCondensed_700Bold, useFonts } from "@expo-google-fonts/barlow-condensed";
import * as Notifications from "expo-notifications";
import { Stack, useRouter } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect } from "react";
import { ActivityIndicator, Platform, View } from "react-native";
import { registerPush } from "@/lib/push";
import { SessionProvider, useSession } from "@/lib/session";
import { color } from "@/lib/theme";

/** Nothing renders until the saved session is read, so a deep link never calls the api unsigned. */
function Screens() {
  const { ready, token } = useSession();
  useEffect(() => {
    if (ready && token) void registerPush(token);
  }, [ready, token]);
  if (!ready)
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: color.oxblood }}>
        <ActivityIndicator color={color.oxbloodInk} />
      </View>
    );
  return (
    <>
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: color.plum } }} />
      {Platform.OS !== "web" ? <OpenFromNotification /> : null}
    </>
  );
}

/** Tapping a notification opens what it's about (a ticket, an offer, the approvals queue). */
function OpenFromNotification() {
  const router = useRouter();
  const last = Notifications.useLastNotificationResponse();
  useEffect(() => {
    const path = last?.notification.request.content.data?.path;
    if (typeof path === "string" && path.startsWith("/")) router.push(path as never);
  }, [last, router]);
  return null;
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
