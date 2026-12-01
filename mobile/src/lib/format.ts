/** ₹1,234 from paise, Indian digit grouping. */
export const rupees = (paise: number) =>
  "₹" + Math.round(paise / 100).toLocaleString("en-IN");

/** 19:45 in IST, the cinema's clock. */
export const istTime = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" });
