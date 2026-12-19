"use client";

import { Analytics, type BeforeSendEvent } from "@vercel/analytics/next";
import { useParams, usePathname } from "next/navigation";
import { cleanUrl } from "@/lib/analytics-url";

const beforeSend = (event: BeforeSendEvent) => ({ ...event, url: cleanUrl(event.url) });

/**
 * Vercel Web Analytics, page views only. `beforeSend` cleans the address, but the library also
 * sends a `route` that skips it: the path with its params named (`/tickets/[orderId]`). An address
 * with no params (a 404 such as `/tickets/<id>/typo`) would go out raw, so it gets a clean one.
 */
export function WebAnalytics() {
  const path = usePathname();
  const hasParams = Object.keys(useParams() ?? {}).length > 0;
  return <Analytics beforeSend={beforeSend} {...(hasParams ? {} : { route: cleanUrl(path) })} />;
}
