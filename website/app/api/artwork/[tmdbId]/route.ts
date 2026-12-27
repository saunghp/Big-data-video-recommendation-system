import { getDetails, hasKey } from "../../../tmdb";

const SIZES = ["300", "780", "1280"]; // the backdrop widths that TMDB offers

function noArtwork(status: number, cacheControl: string) {
  return new Response(null, { status, headers: { "Cache-Control": cacheControl } });
}

/** Redirects to a movie's image on TMDB. The website draws its own artwork if this fails. */
export async function GET(request: Request, { params }: { params: Promise<{ tmdbId: string }> }) {
  const { tmdbId } = await params;
  const size = new URL(request.url).searchParams.get("w") ?? "780";
  if (!/^[1-9]\d{0,9}$/.test(tmdbId) || !SIZES.includes(size)) return noArtwork(400, "no-store");
  if (!hasKey()) return noArtwork(404, "no-store");

  let path: string | null | undefined;
  try {
    path = (await getDetails(Number(tmdbId)))?.backdrop;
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
