import { getDetails, hasKey } from "../../../tmdb";

/** A movie's description from TMDB, or null if there is none. */
export async function GET(_: Request, { params }: { params: Promise<{ tmdbId: string }> }) {
  const { tmdbId } = await params;
  if (!/^[1-9]\d{0,9}$/.test(tmdbId)) return new Response(null, { status: 400 });
  if (!hasKey()) return Response.json({ overview: null }, { headers: { "Cache-Control": "no-store" } });
  try {
    const overview = (await getDetails(Number(tmdbId)))?.overview ?? null;
    return Response.json({ overview }, { headers: { "Cache-Control": "public, max-age=86400" } });
  } catch {
    console.error(`No description for TMDB movie ${tmdbId}: TMDB could not be reached or refused the request`);
    return new Response(null, { status: 502, headers: { "Cache-Control": "no-store" } });
  }
}
