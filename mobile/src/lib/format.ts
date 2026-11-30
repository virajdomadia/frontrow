/** ₹1,234 from paise, Indian digit grouping. */
export const rupees = (paise: number) =>
  "₹" + Math.round(paise / 100).toLocaleString("en-IN");

/** 19:45 in IST, the cinema's clock. */
export const istTime = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" });

/** The CBFC certificate's meaning, as the website words it (web components/movies/badges.tsx). */
export const certNote = (cert: string | null) =>
  ({
    U: "Suitable for all ages",
    UA: "Parental guidance for children under 13",
    "UA 7+": "Parental guidance for children under 7",
    "UA 13+": "Parental guidance for children under 13",
    "UA 16+": "Parental guidance for children under 16",
    A: "Adults only (18+). ID may be checked at the door",
  })[cert ?? ""] ?? "Not yet certified by the CBFC";

/** "Mon 30 Nov" in IST. */
export const istDay = (iso: string) =>
  new Date(iso).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
