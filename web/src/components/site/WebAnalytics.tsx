"use client";

import { Analytics } from "@vercel/analytics/next";
import { SpeedInsights } from "@vercel/speed-insights/next";
import { useParams, usePathname } from "next/navigation";
import { cleanUrl } from "@/lib/analytics-url";

const beforeSend = <T extends { url: string }>(event: T): T => ({ ...event, url: cleanUrl(event.url) });

/**
 * Vercel Web Analytics (page views) and Speed Insights (full page loads only, to stay inside the
 * free allowance). `beforeSend` cleans the address, but both also send a `route` that skips it:
 * the path with its params named (`/tickets/[orderId]`). An address with no params (a 404 such as
 * `/tickets/<id>/typo`) would go out raw, so it gets a clean one.
 */
export function WebAnalytics() {
  const path = usePathname();
  const hasParams = Object.keys(useParams() ?? {}).length > 0;
  const route = hasParams ? {} : { route: cleanUrl(path) };
  return (
    <>
      <Analytics beforeSend={beforeSend} {...route} />
      <SpeedInsights beforeSend={beforeSend} softNavs={false} {...route} />
    </>
  );
}
