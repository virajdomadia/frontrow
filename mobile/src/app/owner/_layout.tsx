import { Tabs } from "expo-router";
import { color, font } from "@/lib/theme";

/** Theatre owner tabs. Setup, scheduling, reports and payouts stay on the website. */
export default function OwnerTabs() {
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
    </Tabs>
  );
}
