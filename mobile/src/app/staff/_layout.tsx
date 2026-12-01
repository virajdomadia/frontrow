import { Redirect, Tabs } from "expo-router";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";

/** Frontrow staff tabs: approvals and support on the phone; catalogue, requests, refunds, payouts and moderation stay on the website. */
export default function StaffTabs() {
  const { token, me } = useSession();
  if (!token) return <Redirect href="/sign-in" />;
  if (me && !me.is_staff) return <Redirect href="/" />; // a link for another role: your own tabs
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: color.oxblood,
        tabBarInactiveTintColor: color.ink3,
        tabBarStyle: { backgroundColor: color.paper, borderTopColor: color.line },
        tabBarLabelStyle: { fontFamily: font.condSemi, fontSize: 15 },
        tabBarIconStyle: { display: "none" },
      }}
    >
      <Tabs.Screen name="index" options={{ title: "Today" }} />
      <Tabs.Screen name="approvals" options={{ title: "Approvals" }} />
      <Tabs.Screen name="support" options={{ title: "Support" }} />
    </Tabs>
  );
}
