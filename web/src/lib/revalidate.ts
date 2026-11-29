"use server";

import { revalidateTag } from "next/cache";

/** A review was posted or removed: the movie page shows it now, not after its minute is up. */
export async function refreshFilm(slug: string) {
  if (/^[a-z0-9-]{1,80}$/.test(slug)) revalidateTag(`film:${slug}`);
}
