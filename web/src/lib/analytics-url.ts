/** The path segments followed by a record id. Films under `/movies/` are public slugs, so not here. */
const RECORD = /(\/(?:book|checkout|tickets|checkin|cinemas|screens|shows|films)\/)(?!new(?:\/|$))[^/]+/gi;
const UUID = /[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/gi;

/**
 * An address (full URL or bare path) as Vercel Web Analytics may see it: no query or hash (they
 * carry pay tokens, searched names and emails), and `[id]` for every show, order or other record id.
 */
export const cleanUrl = (url: string) => url.split(/[?#]/)[0].replace(RECORD, "$1[id]").replace(UUID, "[id]");
