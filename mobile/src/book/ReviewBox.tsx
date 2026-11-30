import { useState } from "react";
import { Text, View } from "react-native";
import { ApiError, call, type Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Body, Button, Chip, Field, s } from "@/lib/ui";

/** After the show (a ticket was scanned in): rate 1 to 5 and say a line, once. */
export function ReviewBox({ slug, review, onDone }: { slug: string; review: Schemas["MyReview"]; onDone: () => void }) {
  const { token } = useSession();
  const [rating, setRating] = useState(0);
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (review.mine)
    return (
      <View style={s.card}>
        <Text style={s.h2}>Your review</Text>
        <Body>{`${review.mine.rating} of 5${review.mine.body ? `: "${review.mine.body}"` : ""}`}</Body>
        {review.removed_reason ? <Body muted>{`Removed by Frontrow: ${review.removed_reason}`}</Body> : null}
      </View>
    );
  if (!review.can_review) return null;
  return (
    <View style={s.card}>
      <Text style={s.h2}>How was it?</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {[1, 2, 3, 4, 5].map((k) => (
          <Chip key={k} label={`${k} of 5`} on={rating === k} onPress={() => setRating(k)} />
        ))}
      </View>
      <Field label="A line about it (optional)" value={body} onChangeText={setBody} maxLength={1000} multiline />
      {error ? <Text style={s.error}>{error}</Text> : null}
      <Button
        label="Post review"
        busy={busy}
        disabled={!rating}
        onPress={async () => {
          setBusy(true);
          setError(null);
          try {
            await call(`/films/${slug}/reviews`, { token, body: { rating, body: body.trim() || null } });
            onDone();
          } catch (e) {
            setError(e instanceof ApiError ? e.message : "Couldn't post that. Try again.");
          } finally {
            setBusy(false);
          }
        }}
      />
    </View>
  );
}
