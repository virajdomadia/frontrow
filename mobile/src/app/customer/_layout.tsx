import { Redirect, Tabs } from "expo-router";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";

/** Customer tabs: find a film and book, and the tickets you've bought. */
export default function CustomerTabs() {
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
      <Tabs.Screen name="index" options={{ title: "Movies" }} />
      <Tabs.Screen name="tickets" options={{ title: "Tickets" }} />
    </Tabs>
  );
}
