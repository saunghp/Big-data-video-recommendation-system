import Box from "@mui/material/Box";
import Skeleton from "@mui/material/Skeleton";
import Typography from "@mui/material/Typography";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { cache, Suspense } from "react";
import { API } from "../../api";
import BackButton from "../../back-button";
import Banner from "../../banner";
import MovieRow, { LoadingRow } from "../../row";
import type { Movie } from "../../store";
import { shortTitle } from "../../title";
import { getDetails, hasKey, type Details } from "../../tmdb";
import Trailer from "./trailer";

type Props = { params: Promise<{ id: string }> };

/** The movie and similar ones from our API, or null if there is no such movie. */
const getMovie = cache(async (id: string): Promise<{ movie: Movie; similar: Movie[] } | null> => {
  if (!/^[1-9]\d{0,8}$/.test(id)) return null;
  const res = await fetch(`${API}/movies/${id}/similar?limit=12`, { signal: AbortSignal.timeout(8000) });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`API returned ${res.status}`);
  return res.json();
});

/** Extra details from TMDB. The page works without them. */
const getExtras = cache(async (movie: Movie): Promise<Details | null> => {
  if (!movie.tmdb_id || !hasKey()) return null;
  return getDetails(movie.tmdb_id).catch(() => null);
});

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { id } = await params;
  const found = await getMovie(id).catch(() => undefined);
  if (found === undefined) return {}; // the API is down, and the page says so
  if (!found) return { title: "Movie not found" };
  const { movie } = found;
  const extras = await getExtras(movie);
  const name = shortTitle(movie.title);
  const title = movie.year ? `${name} (${movie.year})` : name;
  const description = extras?.overview ?? `Movies similar to ${name}`;
  const images = extras?.backdrop ? [`https://image.tmdb.org/t/p/w1280${extras.backdrop}`] : [];
  return { title, description, openGraph: { title, description, images, type: "video.movie" } };
}

export default function MoviePage({ params }: Props) {
  return (
    <>
      <BackButton />
      <Suspense fallback={<LoadingMovie />}>
        <MovieView params={params} />
      </Suspense>
    </>
  );
}

async function MovieView({ params }: Props) {
  const found = await getMovie((await params).id);
  if (!found) notFound();
  const { movie, similar } = found;
  return (
    <>
      <Banner
        key={movie.movie_id}
        movie={movie}
        extra={
          <Suspense fallback={null}>
            <Length movie={movie} />
          </Suspense>
        }
      />
      <Suspense fallback={<Skeleton variant="rounded" sx={{ mt: 5, height: 280 }} />}>
        <About movie={movie} />
      </Suspense>
      {similar.length > 0 && <MovieRow title="More like this" movies={similar} />}
    </>
  );
}

async function Length({ movie }: { movie: Movie }) {
  const minutes = (await getExtras(movie))?.runtime;
  if (!minutes) return null;
  const hours = Math.floor(minutes / 60);
  // Non-breaking spaces keep the length on one line
  return `, ${[hours && `${hours}\u00a0hr`, minutes % 60 && `${minutes % 60}\u00a0min`].filter(Boolean).join("\u00a0")}`;
}

async function About({ movie }: { movie: Movie }) {
  const extras = await getExtras(movie);
  if (!extras?.overview && !extras?.trailer) return null;
  const { overview, trailer } = extras;
  return (
    <Box
      component="section"
      sx={{
        mt: 5, display: "grid", gap: { xs: 3, md: 5 }, alignItems: "start",
        gridTemplateColumns: { xs: "minmax(0, 1fr)", md: overview && trailer ? "minmax(0, 2fr) minmax(0, 3fr)" : "minmax(0, 720px)" },
      }}
    >
      {overview && (
        <Box>
          <Typography variant="h2" sx={{ mb: 1.5 }}>About</Typography>
          <Typography sx={{ fontSize: 17, lineHeight: 1.65 }}>{overview}</Typography>
        </Box>
      )}
      {trailer && <Trailer key={trailer} movie={movie} youtubeId={trailer} />}
    </Box>
  );
}

function LoadingMovie() {
  return (
    <>
      <Skeleton variant="rounded" sx={{ width: "100%", height: { xs: 460, md: 440 } }} />
      <LoadingRow />
    </>
  );
}
