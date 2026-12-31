import "server-only"; // the build fails if this file, which reads the key, is used in the browser
import { cacheLife } from "next/cache";

export type Details = {
  backdrop: string | null; // the path of the wide image
  overview: string | null;
  runtime: number | null; // minutes
  trailer: string | null; // YouTube id
};
type Video = { site: string; type: string; official: boolean; key: string };

export const hasKey = () => !!process.env.TMDB_API_KEY;

/**
 * What TMDB knows about a movie, or null if TMDB doesn't have it. Throws if TMDB can't be reached.
 * This is only for showing: never use it to train a model or to rank movies.
 */
export async function getDetails(tmdbId: number): Promise<Details | null> {
  "use cache";
  cacheLife("weeks"); // at most 30 days. TMDB does not allow more than 6 months

  // The key is part of this URL, so never log the URL or send it to the browser
  const url = `https://api.themoviedb.org/3/movie/${tmdbId}?append_to_response=videos&api_key=${process.env.TMDB_API_KEY}`;
  const res = await fetch(url, { signal: AbortSignal.timeout(8000) });
  if (res.status === 404) return null;
  // Errors are thrown, not returned, so that they are not cached
  if (!res.ok) throw new Error(`TMDB returned ${res.status}`);
  const data = await res.json();

  const videos: Video[] = data.videos?.results ?? [];
  const trailers = videos.filter(
    (v) => v.site === "YouTube" && v.type === "Trailer" && /^[\w-]{11}$/.test(v.key),
  );
  return {
    backdrop: data.backdrop_path ?? null,
    overview: data.overview || null,
    runtime: data.runtime || null,
    trailer: (trailers.find((v) => v.official) ?? trailers[0])?.key ?? null,
  };
}
