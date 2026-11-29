import { useRouter } from "expo-router";
import { useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, call, type Token } from "@/lib/api";
import { useSession } from "@/lib/session";
import { color, font } from "@/lib/theme";
import { Body, Button, Field, s } from "@/lib/ui";

/** Email code (the same one the website sends), then a bearer token kept on the phone. */
export default function SignIn() {
  const router = useRouter();
  const { signIn } = useSession();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(what: string, job: () => Promise<void>) {
    setBusy(what);
    setError(null);
    try {
      await job();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Try again.");
    } finally {
      setBusy(null);
    }
  }

  const sendCode = () =>
    run("code", async () => {
      await call("/auth/code", { body: { email: email.trim(), door: "business" } });
      setSent(true);
    });

  const verify = () =>
    run("verify", async () => {
      await signIn(await call<Token>("/auth/token", { body: { email: email.trim(), code: code.trim() } }));
      router.replace("/");
    });

  const demo = (as: "owner" | "staff") =>
    run(as, async () => {
      await signIn(await call<Token>("/auth/demo/token", { body: { as } }));
      router.replace("/");
    });

  return (
    <View style={s.page}>
      <View style={st.band}>
        <SafeAreaView edges={["top"]}>
          <Text style={st.brand}>Frontrow</Text>
          <Text style={st.tag}>At the door</Text>
        </SafeAreaView>
      </View>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView contentContainerStyle={[s.pad, { paddingTop: 28 }]} keyboardShouldPersistTaps="handled">
          <Body>Scan tickets and watch today's sales from your phone. Sign in with your cinema account.</Body>
          <Field
            label="Email"
            value={email}
            onChangeText={setEmail}
            autoCapitalize="none"
            autoComplete="email"
            keyboardType="email-address"
            editable={!sent}
            returnKeyType="send"
            onSubmitEditing={sendCode}
          />
          {sent ? (
            <>
              <Field
                label={`6-digit code sent to ${email.trim()}`}
                value={code}
                onChangeText={setCode}
                keyboardType="number-pad"
                autoComplete="one-time-code"
                maxLength={6}
                error={error}
                onSubmitEditing={verify}
              />
              <Button label="Sign in" onPress={verify} busy={busy === "verify"} disabled={code.length !== 6} />
              <Button label="Use another email" kind="quiet" onPress={() => (setSent(false), setCode(""))} />
            </>
          ) : (
            <>
              {error ? (
                <Text style={s.error} accessibilityRole="alert">
                  {error}
                </Text>
              ) : null}
              <Button label="Email me a code" onPress={sendCode} busy={busy === "code"} disabled={!email.includes("@")} />
            </>
          )}

          <View style={st.demo}>
            <Text style={s.label}>Just looking?</Text>
            <Body muted>The demo accounts can look around but not scan real tickets.</Body>
            <Button label="Demo theatre owner" kind="quiet" onPress={() => demo("owner")} busy={busy === "owner"} />
            <Button label="Demo Frontrow staff" kind="quiet" onPress={() => demo("staff")} busy={busy === "staff"} />
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </View>
  );
}

const st = StyleSheet.create({
  band: { backgroundColor: color.oxblood, paddingHorizontal: 20, paddingBottom: 22 },
  brand: { fontFamily: font.cond, fontSize: 40, color: color.oxbloodInk, marginTop: 18, letterSpacing: -0.5 },
  tag: { fontFamily: font.condSemi, fontSize: 18, color: "#F2C9B8" },
  demo: { marginTop: 18, paddingTop: 18, borderTopWidth: 1, borderTopColor: color.line, gap: 10 },
});
