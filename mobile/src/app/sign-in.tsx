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
  const [name, setName] = useState("");
  const [needsName, setNeedsName] = useState(false);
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
      await call("/auth/code", { body: { email: email.trim(), door: "customer" } });
      setSent(true);
    });

  const verify = () =>
    run("verify", async () => {
      try {
        const body = { email: email.trim(), code: code.trim(), ...(needsName ? { name: name.trim() } : {}) };
        await signIn(await call<Token>("/auth/token", { body }));
        router.replace("/");
      } catch (e) {
        if (!(e instanceof ApiError && e.code === "name_required")) throw e;
        setNeedsName(true); // a new email: the same code still works once we have a name
      }
    });

  const demo = (as: "customer" | "owner" | "staff") =>
    run(as, async () => {
      await signIn(await call<Token>("/auth/demo/token", { body: { as } }));
      router.replace("/");
    });

  return (
    <View style={s.page}>
      <View style={st.band}>
        <SafeAreaView edges={["top"]}>
          <Text style={st.brand}>Frontrow</Text>
          <Text style={st.tag}>Films, tickets and the door</Text>
        </SafeAreaView>
      </View>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView contentContainerStyle={[s.pad, { paddingTop: 28 }]} keyboardShouldPersistTaps="handled">
          <Body>Book seats and keep your tickets on the phone. Cinema teams scan at the door. Sign in with your email.</Body>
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
              {needsName ? <Field label="Your name (new to Frontrow)" value={name} onChangeText={setName} autoComplete="name" onSubmitEditing={verify} /> : null}
              <Button label={needsName ? "Create account" : "Sign in"} onPress={verify} busy={busy === "verify"} disabled={code.length !== 6 || (needsName && !name.trim())} />
              <Button label="Use another email" kind="quiet" onPress={() => (setSent(false), setCode(""), setNeedsName(false))} />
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
            <Body muted>The demo customer books with test payments. The demo owner scans demo tickets at a sandbox door. Demo staff look around.</Body>
            <Button label="Demo customer" kind="quiet" onPress={() => demo("customer")} busy={busy === "customer"} />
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
