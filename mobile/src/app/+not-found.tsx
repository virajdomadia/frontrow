import { useRouter } from "expo-router";
import { SafeAreaView } from "react-native-safe-area-context";
import { Body, Button, s, Title } from "@/lib/ui";

/** A link to a screen that doesn't exist (an old notification, a typo): a way home. */
export default function NotFound() {
  const router = useRouter();
  return (
    <SafeAreaView style={[s.page, s.pad]}>
      <Title>Nothing here</Title>
      <Body muted>That screen doesn't exist, or it moved.</Body>
      <Button label="Go home" onPress={() => router.replace("/")} />
    </SafeAreaView>
  );
}
