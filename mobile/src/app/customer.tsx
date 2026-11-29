import { useRouter } from "expo-router";
import { Linking, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { WEB_URL } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Body, Button, s, Title } from "@/lib/ui";

/** The app is for the door; customers book and keep their tickets on the website. */
export default function Customer() {
  const router = useRouter();
  const { me, signOut } = useSession();
  return (
    <SafeAreaView style={s.page}>
      <View style={[s.pad, { flex: 1, justifyContent: "center" }]}>
        <Title>Book on the website</Title>
        <Body>
          {me ? `Hi ${me.name.split(" ")[0]}. ` : ""}This app is for cinema staff at the door. Your tickets, bookings and
          the seat map are on frontrow.virajdomadia.com, and they work in your phone's browser.
        </Body>
        <Button label="Open the website" onPress={() => Linking.openURL(WEB_URL)} />
        <Button
          label="Sign out"
          kind="quiet"
          onPress={async () => {
            await signOut();
            router.replace("/sign-in");
          }}
        />
      </View>
    </SafeAreaView>
  );
}
