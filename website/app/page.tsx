"use client";

import ArrowBack from "@mui/icons-material/ArrowBack";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Skeleton from "@mui/material/Skeleton";
import Typography from "@mui/material/Typography";
import Link from "next/link";
import { Activity, useEffect, useState } from "react";
import Banner from "./banner";
import MovieCard from "./card";
import Chooser from "./choose/chooser";
import DemoLink from "./demo/link";
import Finding from "./finding";
import { grid, GRID_SIZES } from "./grid";
import MovieRow, { LoadingRow } from "./row";
import { ApiDown } from "./shell";
import { likedIds, useStore, type Movie } from "./store";
import { shortTitle } from "./title";

/** The movie's description: undefined while it loads, null if there is none. */
function useOverview({ tmdb_id: id }: Movie) {
  const [loaded, setLoaded] = useState<{ id: number; overview: string | null }>();
  useEffect(() => {
    if (!id) return;
    let current = true;
    fetch(`/api/overview/${id}`)
      .then((res) => (res.ok ? res.json() : { overview: null }))
      .catch(() => ({ overview: null }))
      .then(({ overview }) => current && setLoaded({ id, overview }));
    return () => {
      current = false;
    };
  }, [id]);
  if (!id) return null;
  return loaded?.id === id ? loaded.overview : undefined;
}

function Hero({ movie }: { movie: Movie }) {
  const source = useStore((s) => s.recs?.source);
  const overview = useOverview(movie);
  const reason = movie.because
    ? `Because you liked ${shortTitle(movie.because)}`
    : source === "top_rated" || source === "mood"
      ? "Top rated by MovieLens users"
      : "Your top match, based on people with similar taste";
  return (
    <Banner
      movie={movie}
      reason={reason}
      description={
        overview !== null && (
          <Typography
            sx={{
              mt: 1.5, maxWidth: "62ch", lineHeight: 1.5, minHeight: "3em", // keeps its place while the text loads
              display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden",
            }}
          >
            {overview}
          </Typography>
        )
      }
    >
      <Button component={Link} href={`/movie/${movie.movie_id}`} variant="outlined" size="large" color="inherit">
        More info
      </Button>
    </Banner>
  );
}

function Movies({ movies }: { movies: Movie[] }) {
  return (
    <Box sx={grid}>
      {movies.map((movie) => (
        <MovieCard
          key={movie.movie_id}
          movie={movie}
          sizes={GRID_SIZES}
        />
      ))}
    </Box>
  );
}

function Loading() {
  return (
    <Box sx={grid} aria-label="Loading movies">
      {Array.from({ length: 6 }, (_, i) => (
        <Skeleton key={i} variant="rounded" sx={{ width: "100%", height: "auto", aspectRatio: "16 / 9" }} />
      ))}
    </Box>
  );
}

function SearchResults() {
  const { query, list, listStatus, search } = useStore();
  return (
    <>
      <Button startIcon={<ArrowBack />} color="inherit" onClick={() => search("")} sx={{ mb: 2, ml: -1 }}>
        Back to home
      </Button>
      <Typography variant="h2" component="h1" sx={{ mb: 4, overflowWrap: "break-word" }}>
        Results for “{query}”
      </Typography>
      {listStatus === "failed" ? (
        <ApiDown />
      ) : listStatus === "loading" ? (
        <Loading />
      ) : list.length === 0 ? (
        <Alert severity="info" variant="outlined">
          No movies match that title. Try a shorter word.
        </Alert>
      ) : (
        <Movies movies={list} />
      )}
    </>
  );
}

function HomeView() {
  const { recs, recsStatus, rows, dismissed, mood, welcomed, finding } = useStore();
  const hasLikes = useStore((s) => likedIds(s).size > 0);
  if (finding) return <Finding />;
  if (recsStatus === "failed") return <ApiDown />;
  if (!recs) {
    return (
      <>
        <Skeleton variant="rounded" sx={{ width: "100%", height: { xs: 460, md: 440 } }} />
        <LoadingRow />
      </>
    );
  }

  if (!recs.guest && !hasLikes && !welcomed) return <Chooser first />;

  const moodRow = rows?.find((row) => row.id === "mood");
  const [top, ...rest] = recs.movies.filter((movie) => !dismissed.includes(movie.movie_id));
  return (
    <>
      {top && <Hero movie={top} />}
      {moodRow && <MovieRow title={moodRow.title} movies={moodRow.movies} />}
      {mood && !rows && <LoadingRow />}
      <MovieRow
        title={recs.source === "top_rated" || recs.source === "mood" ? "Top rated" : "Top picks"}
        movies={rest}
      />
      {rows ? (
        rows.filter((row) => row !== moodRow).map((row) => (
          <MovieRow
            key={row.id}
            title={shortTitle(row.title)}
            movies={row.movies}
            genre={row.id.startsWith("genre-") ? row.id.slice("genre-".length) : undefined}
          />
        ))
      ) : (
        <LoadingRow />
      )}
      <DemoLink />
    </>
  );
}

export default function Home() {
  const searching = useStore((s) => s.query.length >= 2);
  return (
    <>
      {searching && <SearchResults />}
      {/* Kept while searching, so that a new visitor doesn't lose their picks */}
      <Activity mode={searching ? "hidden" : "visible"}>
        <HomeView />
      </Activity>
    </>
  );
}
