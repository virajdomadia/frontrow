import { Redirect } from "expo-router";
import { ActivityIndicator, View } from "react-native";
import { roleOf } from "@/lib/api";
import { useSession } from "@/lib/session";
import { color } from "@/lib/theme";

/** Signed in → the tabs for your role; otherwise the sign-in screen. */
export default function Index() {
  const { ready, token, me } = useSession();
  if (!ready)
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: color.oxblood }}>
        <ActivityIndicator color={color.oxbloodInk} />
      </View>
    );
  if (!token || !me) return <Redirect href="/sign-in" />;
  const role = roleOf(me);
  return <Redirect href={role === "owner" ? "/owner" : role === "staff" ? "/staff" : "/customer"} />;
}
