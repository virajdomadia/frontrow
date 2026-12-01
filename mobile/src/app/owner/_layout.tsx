import { Redirect, Tabs } from "expo-router";
import { roleOf } from "@/lib/api";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";

/** Theatre owner tabs: today, the door, the counter (sell and block seats). Setup, scheduling,
 * reports and payouts stay on the website. */
export default function OwnerTabs() {
  const { token, me } = useSession();
  if (!token) return <Redirect href="/sign-in" />;
  if (me && roleOf(me) !== "owner") return <Redirect href="/" />; // a link for another role: your own tabs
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
      <Tabs.Screen name="door" options={{ title: "Door" }} />
      <Tabs.Screen name="counter" options={{ title: "Counter" }} />
    </Tabs>
  );
}
