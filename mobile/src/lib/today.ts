import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, call, type Schemas } from "./api";
import { useSession } from "./session";

export type Today = Schemas["OwnerToday"];
export type OwnerShow = Schemas["OwnerShow"];

/** The owner's Today board, refreshed every 15 s while the screen is open (the web does 20 s). */
export function useToday() {
  const { token } = useSession();
  const [data, setData] = useState<Today | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const busy = useRef(false);

  const load = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    setLoading(true);
    try {
      setData(await call<Today>("/owner/today", { token }));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load today.");
    } finally {
      busy.current = false;
      setLoading(false);
    }
  }, [token]);

  useFocusEffect(
    useCallback(() => {
      void load();
      const t = setInterval(load, 15_000);
      return () => clearInterval(t);
    }, [load]),
  );
  return { data, error, loading, load };
}

/** The show the door is most likely letting in: the first one today that hasn't ended. */
export function nextShow(shows: OwnerShow[], now = new Date()): OwnerShow | undefined {
  const live = shows.filter((s) => s.status === "scheduled" && Date.parse(s.ends_at) > now.getTime());
  return live.sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at))[0];
}

/** Tomorrow's date in IST (the api's days are IST days), as `YYYY-MM-DD`. */
export const istTomorrow = (now = Date.now()) => new Date(now + (5.5 + 24) * 3600_000).toISOString().slice(0, 10);

/**
 * Tomorrow's shows, fetched only when `want` (nothing left to sell or scan today): an owner in the
 * evening, or a recruiter in another time zone, still sees the next shows instead of empty tabs.
 */
export function useTomorrow(want: boolean): OwnerShow[] | null {
  const { token } = useSession();
  const [shows, setShows] = useState<OwnerShow[] | null>(null);
  useEffect(() => {
    if (!want) return;
    call<Schemas["OwnerShows"]>(`/owner/shows?date=${istTomorrow()}`, { token }).then(
      (d) => setShows(d.shows.filter((x) => x.status === "scheduled").sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at))),
      () => setShows(null),
    );
  }, [want, token]);
  return want ? shows : null;
}
