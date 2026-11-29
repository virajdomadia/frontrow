import { useRouter } from "expo-router";
import { View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useSession } from "@/lib/session";
import { Body, Button, s, Title } from "@/lib/ui";

export default function Today() {
  const router = useRouter();
  const { me, signOut } = useSession();
  const business = me?.businesses[0];
  return (
    <SafeAreaView style={s.page}>
      <View style={s.pad}>
        <Title>{business?.name ?? "Your cinema"}</Title>
        <Body muted>Signed in as {me?.name}.</Body>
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
