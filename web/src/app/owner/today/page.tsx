import { TodayBoard } from "@/components/owner/TodayBoard";
import { api } from "@/lib/api";
import { getMe } from "@/lib/session";

export const metadata = { title: "Today" };

/** L3 · The Today board: every show today, live sales, and the live map with blocked seats. */
// The counter sells only for a verified business (the api refuses the rest).
const PAUSED: Record<string, string> = {
  suspended: "while your business is suspended",
  pending: "until Frontrow verifies your business",
  rejected: "until Frontrow approves your business",
};

export default async function TodayPage() {
  const [today, me, business] = await Promise.all([api("/owner/today", { auth: true }), getMe(), api("/owner/business", { auth: true })]);
  return <TodayBoard initial={today} demo={Boolean(me?.is_demo)} paused={PAUSED[business.status] ?? ""} />;
}
