import { cacheLife } from "next/cache";

const SIZES = ["300", "780", "1280"]; // the backdrop widths that TMDB offers

/** The path of a movie's wide image, or null if it has none. */
async function getBackdrop(tmdbId: string): Promise<string | null> {
  "use cache";
  cacheLife("weeks");

  // The key is part of this URL, so never log the URL or send it to the browser
  const url = `https://api.themoviedb.org/3/movie/${tmdbId}?api_key=${process.env.TMDB_API_KEY}`;
  const res = await fetch(url, { signal: AbortSignal.timeout(8000) });
  if (res.status === 404) return null;
  // Errors are thrown, not returned, so that they are not cached
  if (!res.ok) throw new Error(`TMDB returned ${res.status}`);
  return (await res.json()).backdrop_path ?? null;
}

function noArtwork(status: number, cacheControl: string) {
  return new Response(null, { status, headers: { "Cache-Control": cacheControl } });
}

/** Redirects to a movie's image on TMDB. The website draws its own artwork if this fails. */
export async function GET(request: Request, { params }: { params: Promise<{ tmdbId: string }> }) {
  const { tmdbId } = await params;
  const size = new URL(request.url).searchParams.get("w") ?? "780";
  if (!/^[1-9]\d{0,9}$/.test(tmdbId) || !SIZES.includes(size)) return noArtwork(400, "no-store");
  if (!process.env.TMDB_API_KEY) return noArtwork(404, "no-store");

  let path: string | null;
  try {
    path = await getBackdrop(tmdbId);
  } catch {
    console.error(`No artwork for TMDB movie ${tmdbId}: TMDB could not be reached or refused the request`);
    return noArtwork(502, "no-store");
  }
  if (!path) return noArtwork(404, "public, max-age=86400");
  return new Response(null, {
    status: 302,
    headers: {
      Location: `https://image.tmdb.org/t/p/w${size}${path}`,
      "Cache-Control": "public, max-age=86400",
    },
  });
}
