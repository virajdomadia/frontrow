/** app/robots.ts + next.config.ts — every crawler is asked to stay out, and nothing is indexed. */
import assert from "node:assert/strict";
import { test } from "node:test";
import nextConfig from "../next.config.ts";
import robots from "../src/app/robots.ts";

test("robots.txt disallows everything for every user agent, with no sitemap", () => {
  const r = robots();
  assert.deepEqual(r.rules, { userAgent: "*", disallow: "/" });
  assert.equal(r.sitemap, undefined);
});

test("every page and file is sent noindex, nofollow", async () => {
  const rules = (await nextConfig.headers?.()) ?? [];
  const page = rules.find((r) => r.source === "/((?!api/).*)");
  assert.ok(page);
  assert.ok(page.headers.some((h) => h.key === "X-Robots-Tag" && h.value === "noindex, nofollow"));
});
