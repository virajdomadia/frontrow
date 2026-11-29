"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { SiteHeader, type NavItem } from "@/components/site/SiteHeader";

/** The staff console's header; the active section follows the path (Approvals and Cinemas
 *  share /staff/businesses, told apart by `status`). */
export function StaffHeader({ nav }: { nav: NavItem[] }) {
  const path = usePathname();
  const status = useSearchParams().get("status");
  const active = path.startsWith("/staff/businesses")
    ? !status || status === "pending"
      ? "approvals"
      : "cinemas"
    : path.startsWith("/staff/requests")
      ? "requests"
      : path.startsWith("/staff/bookings")
        ? "support"
        : path.startsWith("/staff/marketplace")
          ? "marketplace"
          : path.startsWith("/staff/payouts")
            ? "payouts"
            : path.startsWith("/staff/reviews")
              ? "reviews"
          : path.startsWith("/staff/films")
            ? "films"
            : path.startsWith("/staff/outbox")
              ? "outbox"
              : undefined;
  return <SiteHeader nav={nav} active={active} badge="Staff" wide />;
}
