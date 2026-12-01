import * as SecureStore from "expo-secure-store";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Platform } from "react-native";
import { signOutBlock } from "@/scan/core";
import { clearDoor, pendingCount } from "@/scan/store";
import { syncNow } from "@/scan/sync";
import { clearWallet } from "@/wallet/store";
import { ApiError, call, type Me, type Token } from "./api";
import { cancelHoldReminder, forgetPush } from "./push";

// expo-secure-store has no web build; `expo start --web` keeps the session for the tab only.
const tab = (key: string) => ({
  get: () => { try { return sessionStorage.getItem(key); } catch { return null; } },
  set: (v: string) => { try { sessionStorage.setItem(key, v); } catch {} },
  clear: () => { try { sessionStorage.removeItem(key); } catch {} },
});
const secure = (key: string) => ({
  get: () => (Platform.OS === "web" ? Promise.resolve(tab(key).get()) : SecureStore.getItemAsync(key)),
  set: (v: string) => (Platform.OS === "web" ? tab(key).set(v) : SecureStore.setItemAsync(key, v)),
  clear: () => (Platform.OS === "web" ? tab(key).clear() : SecureStore.deleteItemAsync(key)),
});
const store = secure("frontrow.session");
// A sign-out that couldn't reach the api: its token is revoked on the next launch, which also
// stops the server pushing that account to this phone.
const unrevoked = secure("frontrow.revoke");

async function revoke(token: string): Promise<boolean> {
  try {
    await call("/auth/token", { method: "DELETE", token });
    return true;
  } catch (e) {
    return e instanceof ApiError && e.status !== 0; // refused (already gone) counts as done
  }
}

/** The door's and wallet's local copies belong to whoever was signed in. */
const clearPhone = () => Promise.all([clearWallet().catch(() => undefined), clearDoor().catch(() => undefined)]);

type Session = {
  ready: boolean;
  token: string | null;
  me: Me | null;
  signIn: (t: Token) => Promise<void>;
  /** Returns why it didn't sign out (unsynced door scans), or null once signed out. */
  signOut: (opts?: { discardScans?: boolean }) => Promise<{ pending: number; message: string } | null>;
};

const Ctx = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    (async () => {
      const old = await unrevoked.get();
      if (old) void revoke(old).then((done) => (done ? unrevoked.clear() : undefined));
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
          if (e instanceof ApiError && e.status === 401) {
            await store.clear();
            await clearPhone();
          }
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

  const signOut = useCallback(async (opts: { discardScans?: boolean } = {}) => {
    await syncNow(token).catch(() => undefined); // queued door scans reach the server if they can
    const pending = await pendingCount().catch(() => 0);
    const message = signOutBlock(pending, !!opts.discardScans);
    if (message) return { pending, message };
    await forgetPush(token);
    await cancelHoldReminder();
    if (token && !(await revoke(token))) await unrevoked.set(token);
    await store.clear();
    await clearPhone(); // the next person on this phone doesn't get your tickets or customers
    setToken(null);
    setMe(null);
    return null;
  }, [token]);

  const value = useMemo(() => ({ ready, token, me, signIn, signOut }), [ready, token, me, signIn, signOut]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}
