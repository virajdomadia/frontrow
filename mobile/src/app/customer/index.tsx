import { useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { Image, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, asset, call, type Schemas } from "@/lib/api";
import { rupees } from "@/lib/format";
import { useSession } from "@/lib/session";
import { color, font, radius } from "@/lib/theme";
import { Body, Field, s } from "@/lib/ui";
import { useSignOut } from "@/lib/TabTitle";

type Film = Schemas["FilmCard"];

/** Home: what's on now and coming soon, and a search by title or genre. */
export default function Home() {
  const router = useRouter();
  const { me } = useSession();
  const signOut = useSignOut();
  const [home, setHome] = useState<Schemas["Home"] | null>(null);
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Film[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setHome(await call<Schemas["Home"]>("/home"));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load the films.");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => void load(), [load]);

  useEffect(() => {
    const text = q.trim();
    if (text.length < 2) return setFound(null);
    const t = setTimeout(async () => {
      try {
        setFound((await call<Schemas["FilmList"]>(`/films?q=${encodeURIComponent(text)}`)).films);
      } catch {
        setFound([]);
      }
    }, 300);
    return () => clearTimeout(t);
  }, [q]);

  const open = (f: Film) => router.push({ pathname: "/movie/[slug]", params: { slug: f.slug } });

  return (
    <View style={s.page}>
      <View style={st.band}>
        <SafeAreaView edges={["top"]} style={st.bandRow}>
          <View style={{ flex: 1 }}>
            <Text style={st.brand}>Frontrow</Text>
            <Text style={st.hi}>{me ? `Hi ${me.name.split(" ")[0]}` : "Book a film"}</Text>
          </View>
          <Pressable accessibilityRole="button" hitSlop={12} onPress={() => void signOut()}>
            <Text style={st.signOut}>Sign out</Text>
          </Pressable>
        </SafeAreaView>
      </View>
      <ScrollView contentContainerStyle={s.pad} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={loading && !!home} onRefresh={load} />}>
        <Field label="Search films" value={q} onChangeText={setQ} placeholder="Title or genre" returnKeyType="search" autoCorrect={false} />
        {error ? (
          <Text style={s.error} accessibilityRole="alert">
            {error}
          </Text>
        ) : null}
        {found ? (
          <>
            <Text style={s.h2}>Results</Text>
            {found.length === 0 ? <Body muted>No film matches "{q.trim()}".</Body> : found.map((f) => <FilmRow key={f.id} film={f} onPress={() => open(f)} />)}
          </>
        ) : home ? (
          <>
            <Text style={s.h2}>Now showing</Text>
            {home.now_showing.length === 0 ? <Body muted>Nothing is showing right now.</Body> : null}
            {home.now_showing.map((f) => (
              <FilmRow key={f.id} film={f} onPress={() => open(f)} />
            ))}
            {home.coming_soon.length ? <Text style={s.h2}>Coming soon</Text> : null}
            {home.coming_soon.map((f) => (
              <FilmRow key={f.id} film={f} onPress={() => open(f)} />
            ))}
          </>
        ) : !error ? (
          <Body muted>Loading films...</Body>
        ) : null}
      </ScrollView>
    </View>
  );
}

function FilmRow({ film, onPress }: { film: Film; onPress: () => void }) {
  const soon = film.status === "coming_soon";
  const facts = [film.cert, film.runtime_min ? `${Math.floor(film.runtime_min / 60)}h ${film.runtime_min % 60}m` : null, film.languages.join(", ")].filter(Boolean).join(", ");
  return (
    <Pressable accessibilityRole="button" onPress={onPress} style={({ pressed }) => [st.film, pressed && { transform: [{ scale: 0.99 }] }]}>
      <Image source={{ uri: asset(film.poster_url) }} style={st.poster} accessibilityIgnoresInvertColors />
      <View style={{ flex: 1, gap: 4 }}>
        <Text style={st.title} numberOfLines={2}>
          {film.title}
        </Text>
        <Text style={s.meta}>{facts}</Text>
        <Text style={[s.meta, { color: soon ? color.amberInk : color.mintInk, fontWeight: "600" }]}>
          {soon
            ? `Opens ${new Date(film.release_date).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}`
            : film.from_price_paise
              ? `From ${rupees(film.from_price_paise)}, ${film.show_count} shows`
              : "No shows this week"}
        </Text>
      </View>
    </Pressable>
  );
}

const st = StyleSheet.create({
  band: { backgroundColor: color.oxblood, paddingHorizontal: 20, paddingBottom: 16 },
  bandRow: { flexDirection: "row", alignItems: "flex-end", gap: 12, paddingTop: 12 },
  brand: { fontFamily: font.cond, fontSize: 30, color: color.oxbloodInk },
  hi: { fontFamily: font.condSemi, fontSize: 17, color: "#F2C9B8" },
  signOut: { color: color.oxbloodInk, fontSize: 15, textDecorationLine: "underline", paddingBottom: 4 },
  film: { flexDirection: "row", gap: 14, backgroundColor: color.plum2, borderRadius: radius.card, borderWidth: 1, borderColor: color.line, padding: 10 },
  poster: { width: 72, height: 108, borderRadius: radius.chip, backgroundColor: color.plum3 },
  title: { fontFamily: font.cond, fontSize: 22, color: color.ink },
});
