import type { MetadataRoute } from "next";

/**
 * `/robots.txt`: every crawler stays out (2026-12-13), link-preview bots included.
 *
 * Frontrow is a portfolio project: people reach it from the portfolio link, not from search.
 * Crawlers were almost all of its traffic, and each one that reached an expired page or the api
 * woke the Python api from cold, which is what used up the Vercel Hobby account's 4 h of Fluid
 * Active CPU. So there is no sitemap, the root layout and `next.config.ts` send `noindex`, and
 * no bot is asked in (a shared link shows no preview card; that is the trade).
 *
 * This is a request, not a lock: a bot that ignores it is the Vercel Firewall's job.
 */
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", disallow: "/" } };
}
