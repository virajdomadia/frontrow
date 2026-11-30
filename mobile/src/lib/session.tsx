import * as SecureStore from "expo-secure-store";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Platform } from "react-native";
import { clearWallet } from "@/wallet/store";
import { ApiError, call, type Me, type Token } from "./api";
import { cancelHoldReminder, forgetPush } from "./push";

const KEY = "frontrow.session";
// expo-secure-store has no web build; `expo start --web` keeps the session for the tab only.
const tab = {
  get: () => { try { return sessionStorage.getItem(KEY); } catch { return null; } },
  set: (v: string) => { try { sessionStorage.setItem(KEY, v); } catch {} },
  clear: () => { try { sessionStorage.removeItem(KEY); } catch {} },
};
const store = {
  get: () => (Platform.OS === "web" ? Promise.resolve(tab.get()) : SecureStore.getItemAsync(KEY)),
  set: (v: string) => (Platform.OS === "web" ? tab.set(v) : SecureStore.setItemAsync(KEY, v)),
  clear: () => (Platform.OS === "web" ? tab.clear() : SecureStore.deleteItemAsync(KEY)),
};

type Session = {
  ready: boolean;
  token: string | null;
  me: Me | null;
  signIn: (t: Token) => Promise<void>;
  signOut: () => Promise<void>;
};

const Ctx = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    (async () => {
      const raw = await store.get();
      const saved = raw ? (JSON.parse(raw) as { token: string; me: Me }) : null;
      if (saved) {
        try {
          const fresh = await call<Me>("/auth/me", { token: saved.token });
          await store.set(JSON.stringify({ token: saved.token, me: fresh }));
          setToken(saved.token);
          setMe(fresh);
        } catch (e) {
          // Only a refused token signs out; offline at the door keeps the last known account so
          // the saved scan lists still work.
          if (e instanceof ApiError && e.status === 401) await store.clear();
          else {
            setToken(saved.token);
            setMe(saved.me);
          }
        }
      }
      setReady(true);
    })();
  }, []);

  const signIn = useCallback(async (t: Token) => {
    await store.set(JSON.stringify({ token: t.token, me: t.me }));
    setToken(t.token);
    setMe(t.me);
  }, []);

  const signOut = useCallback(async () => {
    await forgetPush(token);
    await cancelHoldReminder();
    if (token) await call("/auth/token", { method: "DELETE", token }).catch(() => undefined);
    await store.clear();
    await clearWallet().catch(() => undefined); // the next person on this phone doesn't get your tickets
    setToken(null);
    setMe(null);
  }, [token]);

  const value = useMemo(() => ({ ready, token, me, signIn, signOut }), [ready, token, me, signIn, signOut]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}
