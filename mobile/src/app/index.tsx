import { Redirect } from "expo-router";
import { roleOf } from "@/lib/api";
import { useSession } from "@/lib/session";

/** Signed in → the tabs for your role; otherwise the sign-in screen. */
export default function Index() {
  const { token, me } = useSession();
  if (!token || !me) return <Redirect href="/sign-in" />;
  const role = roleOf(me);
  return <Redirect href={role === "owner" ? "/owner" : role === "staff" ? "/staff" : "/customer"} />;
}
