import type { components } from "./api-types";

/** Typed bodies from `api/openapi.json` (`npm run gen:api`), nothing typed by hand. */
export type Schemas = components["schemas"];
export type Me = Schemas["Me"];
export type Token = Schemas["Token"];

// Inlined at bundle time (EXPO_PUBLIC_*). Local dev: http://<your LAN IP>:8000.
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? "https://frontrow-api.virajdomadia.com").replace(/\/$/, "");
export const WEB_URL = process.env.EXPO_PUBLIC_WEB_URL ?? "https://frontrow.virajdomadia.com";

/** Posters and other site images live on the website ("/img/posters/x.png"). */
export const asset = (url: string) => (url.startsWith("http") ? url : WEB_URL + url);

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown> | undefined;
  constructor(status: number, code: string, message: string, details?: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

/** JSON call with the bearer token; throws `ApiError` (status 0 = no network, or no answer within `timeoutMs`). */
export async function call<T>(
  path: string,
  init: { method?: string; body?: unknown; token?: string | null; timeoutMs?: number } = {},
): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      signal: init.timeoutMs ? AbortSignal.timeout(init.timeoutMs) : undefined,
      method: init.method ?? (init.body === undefined ? "GET" : "POST"),
      headers: {
        accept: "application/json",
        ...(init.body === undefined ? {} : { "content-type": "application/json" }),
        ...(init.token ? { authorization: `Bearer ${init.token}` } : {}),
      },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ApiError(0, "offline", "No connection. Check the phone's internet.");
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error;
    throw new ApiError(res.status, err?.code ?? "error", err?.message ?? `Request failed (${res.status})`, err?.details);
  }
  return data as T;
}

export type Role = "owner" | "staff" | "customer";

/** Owner first: a cinema account is what the phone is for. */
export function roleOf(me: Me): Role {
  if (me.businesses.length > 0) return "owner";
  if (me.is_staff) return "staff";
  return "customer";
}
