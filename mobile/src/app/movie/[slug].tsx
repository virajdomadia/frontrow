import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { Image, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, asset, call, type Schemas } from "@/lib/api";
import { certNote, istDay, istTime } from "@/lib/format";
import { color, font, radius } from "@/lib/theme";
import { Body, Button, Chip, s } from "@/lib/ui";

type Shows = Schemas["FilmShows"];

/** A film: what it is, then its showtimes by language and format, day, and cinema. */
export default function Movie() {
  const router = useRouter();
  const { slug } = useLocalSearchParams<{ slug: string }>();
  const [film, setFilm] = useState<Schemas["FilmDetail"] | null>(null);
  const [shows, setShows] = useState<Shows | null>(null);
  const [pick, setPick] = useState<{ date?: string; language?: string; format?: string }>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    call<Schemas["FilmDetail"]>(`/films/${slug}`).then(setFilm, (e) => setError(e instanceof ApiError ? e.message : "Couldn't load this film."));
  }, [slug]);
  useEffect(() => {
    const q = new URLSearchParams(Object.entries(pick).filter(([, v]) => v) as [string, string][]);
    call<Shows>(`/films/${slug}/shows?${q}`).then(setShows, () => setShows(null));
  }, [slug, pick]);

  return (
    <SafeAreaView style={s.page} edges={["top"]}>
      <Stack.Screen options={{ title: film?.title ?? "" }} />
      <ScrollView contentContainerStyle={[s.pad, { paddingBottom: 40 }]}>
        <Button label="Back" kind="quiet" onPress={() => (router.canGoBack() ? router.back() : router.replace("/customer"))} />
        {error ? <Text style={s.error}>{error}</Text> : null}
        {film ? (
          <>
            <View style={{ flexDirection: "row", gap: 16 }}>
              <Image source={{ uri: asset(film.poster_url) }} style={st.poster} accessibilityIgnoresInvertColors />
              <View style={{ flex: 1, gap: 6 }}>
                <Text style={st.title}>{film.title}</Text>
                <Text style={s.meta}>{[film.genres.join(", "), film.runtime_min ? `${film.runtime_min} min` : null].filter(Boolean).join(". ")}</Text>
                <View style={st.cert}>
                  <Text style={st.certText}>{film.cert ?? "TBC"}</Text>
                </View>
                <Text style={s.meta}>{certNote(film.cert)}</Text>
                {film.reviews.rating ? <Text style={s.meta}>{`${film.reviews.rating.average.toFixed(1)} of 5 from ${film.reviews.rating.count} ratings`}</Text> : null}
              </View>
            </View>
            <Body>{film.synopsis}</Body>
          </>
        ) : !error ? (
          <Body muted>Loading...</Body>
        ) : null}

        {shows ? (
          <>
            <Text style={s.h2}>Showtimes</Text>
            {shows.versions.length > 1 ? (
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
                {shows.versions.map((v) => (
                  <Chip
                    key={`${v.language}-${v.format}`}
                    label={`${v.language} ${v.format}`}
                    on={shows.language === v.language && shows.format === v.format}
                    onPress={() => setPick((p) => ({ ...p, language: v.language, format: v.format }))}
                  />
                ))}
              </ScrollView>
            ) : null}
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
              {shows.dates.map((d) => (
                <Chip key={d.date} label={istDay(d.date)} on={shows.date === d.date} disabled={d.show_count === 0} onPress={() => setPick((p) => ({ ...p, date: d.date }))} />
              ))}
            </ScrollView>
            {shows.cinemas.length === 0 ? <Body muted>No shows on this day. Try another.</Body> : null}
            {shows.cinemas.map((c) => (
              <View key={c.id} style={s.card}>
                <Text style={st.cinema}>{c.name}</Text>
                <Text style={s.meta}>{c.area}</Text>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                  {c.shows.map((slot) => (
                    <Chip
                      key={slot.id}
                      label={`${istTime(slot.starts_at)}${slot.fill === "sold_out" ? " full" : slot.fill === "filling" ? " filling" : ""}`}
                      onPress={() => router.push({ pathname: "/book/[showId]", params: { showId: slot.id } })}
                    />
                  ))}
                </View>
              </View>
            ))}
          </>
        ) : null}
      </ScrollView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  poster: { width: 110, height: 165, borderRadius: radius.card, backgroundColor: color.plum3 },
  title: { fontFamily: font.cond, fontSize: 30, color: color.ink, lineHeight: 32 },
  cert: { alignSelf: "flex-start", borderWidth: 1.5, borderColor: color.ink, borderRadius: radius.chip, paddingHorizontal: 6, paddingVertical: 1 },
  certText: { fontFamily: font.cond, fontSize: 15, color: color.ink },
  cinema: { fontSize: 17, fontWeight: "600", color: color.ink },
});
