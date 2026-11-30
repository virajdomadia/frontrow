import { Redirect, Tabs } from "expo-router";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";

/** Theatre owner tabs: today, the door, the counter (sell and block seats). Setup, scheduling,
 * reports and payouts stay on the website. */
export default function OwnerTabs() {
  const { token } = useSession();
  if (!token) return <Redirect href="/sign-in" />;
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
