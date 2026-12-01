/**
 * v4 "Get the app" links, from the environment so the landing section stays hidden until a real
 * link exists. APP_EXPO_GO_URL: the `exp://u.expo.dev/...` link of a published EAS Update (opens
 * in Expo Go). APP_APK_URL: the EAS build's install page. Only http(s) and exp(s) links count.
 */
export type AppLinks = { expoGo: string | null; apk: string | null; qr: string };

const ok = (v: string | undefined, schemes: string[]) => {
  const s = v?.trim();
  if (!s) return null;
  try {
    return schemes.includes(new URL(s).protocol) ? s : null;
  } catch {
    return null;
  }
};

export function appLinks(env: Record<string, string | undefined> = process.env): AppLinks | null {
  const expoGo = ok(env.APP_EXPO_GO_URL, ["exp:", "exps:", "https:"]);
  const apk = ok(env.APP_APK_URL, ["https:"]);
  if (!expoGo && !apk) return null;
  return { expoGo, apk, qr: (expoGo ?? apk)! };
}

/** Where `/app-pay` sends the payment back: the app's own scheme (or Expo Go's), never a website. */
export const appReturn = (back: string | null) => ok(back ?? undefined, ["frontrow:", "exp:", "exps:"]);
