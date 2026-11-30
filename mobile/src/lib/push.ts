import Constants from "expo-constants";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { reminderAt } from "@/book/logic";
import { call } from "./api";

/**
 * Notifications (v4 M4). Two kinds:
 * - the hold reminder, scheduled on the phone itself ("2 minutes left on your hold"), works
 *   anywhere, Expo Go included;
 * - server push (booking confirmed, waitlist offer, a cinema to approve) needs the phone's Expo
 *   push token, which needs the EAS project id (`eas init`) and a dev build or the APK: Expo Go
 *   on Android no longer receives remote push. Without them the app just skips registering.
 */
const native = Platform.OS !== "web";
if (native)
  Notifications.setNotificationHandler({
    handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
  });

let pushToken: string | null = null;

async function allowed(): Promise<boolean> {
  if (!native) return false;
  if (Platform.OS === "android")
    await Notifications.setNotificationChannelAsync("default", { name: "Frontrow", importance: Notifications.AndroidImportance.HIGH });
  const current = await Notifications.getPermissionsAsync();
  return current.granted || (await Notifications.requestPermissionsAsync()).granted;
}

/** After sign-in: send this phone's push token to the api. Quietly does nothing when it can't. */
export async function registerPush(token: string): Promise<void> {
  try {
    const projectId = Constants.expoConfig?.extra?.eas?.projectId as string | undefined;
    if (!projectId || !(await allowed())) return;
    pushToken = (await Notifications.getExpoPushTokenAsync({ projectId })).data;
    await call("/devices", { method: "PUT", token, body: { token: pushToken, platform: Platform.OS } });
  } catch {
    // Expo Go, no network, or permission refused: local reminders still work
  }
}

/** On sign-out: this phone stops getting the account's pushes. */
export async function forgetPush(token: string | null): Promise<void> {
  if (!pushToken || !token) return;
  await call("/devices", { method: "DELETE", token, body: { token: pushToken } }).catch(() => undefined);
  pushToken = null;
}

let reminder: string | null = null;

/** Schedule (or move) the hold reminder; `offset` = server clock - phone clock. */
export async function remindHold(expiresAt: string | null, offset: number, path: string): Promise<void> {
  await cancelHoldReminder();
  const at = expiresAt ? reminderAt(expiresAt, Date.now(), offset) : null;
  if (!at || !(await allowed().catch(() => false))) return;
  reminder = await Notifications.scheduleNotificationAsync({
    content: { title: "2 minutes left on your hold", body: "Pay now, or the seats go back on sale.", data: { path } },
    trigger: { type: Notifications.SchedulableTriggerInputTypes.DATE, date: at },
  }).catch(() => null);
}

export async function cancelHoldReminder(): Promise<void> {
  if (reminder) await Notifications.cancelScheduledNotificationAsync(reminder).catch(() => undefined);
  reminder = null;
}
