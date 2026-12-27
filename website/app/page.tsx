"use client";

import ArrowBack from "@mui/icons-material/ArrowBack";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Skeleton from "@mui/material/Skeleton";
import Typography from "@mui/material/Typography";
import Link from "next/link";
import Banner from "./banner";
import MovieCard from "./card";
import MovieRow, { LoadingRow } from "./row";
import { ApiDown } from "./shell";
import { useStore, type Movie } from "./store";

function Hero({ movie }: { movie: Movie }) {
  const source = useStore((s) => s.recs?.source);
  const reason = movie.because
    ? `Because you liked ${movie.because}`
    : source === "popular"
      ? "The most rated movie"
      : "Your top match, based on people with similar taste";
  return (
    <Banner movie={movie} reason={reason}>
      <Button component={Link} href={`/movie/${movie.movie_id}`} variant="outlined" size="large" color="inherit">
        More info
      </Button>
    </Banner>
  );
}

const grid = {
  display: "grid",
  gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", md: "1fr 1fr 1fr" },
  columnGap: 2.5,
  rowGap: 4,
};

function Movies({ movies }: { movies: Movie[] }) {
  return (
    <Box sx={grid}>
      {movies.map((movie) => (
        <MovieCard
          key={movie.movie_id}
          movie={movie}
          sizes="(max-width: 600px) 100vw, (max-width: 900px) 50vw, 380px"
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
        Back to your picks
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
  const { recs, recsStatus, rows, pending, dismissed, resetChoices } = useStore();
  if (recsStatus === "failed") return <ApiDown />;
  if (!recs) {
    return (
      <>
        <Skeleton variant="rounded" sx={{ width: "100%", height: { xs: 380, md: 440 } }} />
        <LoadingRow />
      </>
    );
  }

  const [top, ...rest] = recs.movies.filter((movie) => !dismissed.includes(movie.movie_id));
  return (
    <>
      {top && <Hero movie={top} />}
      <MovieRow
        title={recs.source === "popular" ? "Popular with everyone" : "Top picks"}
        movies={rest}
        action={
          (recs.liked.length > 0 || dismissed.length > 0) && (
            <Button color="inherit" onClick={resetChoices} disabled={pending.length > 0}>
              Reset choices
            </Button>
          )
        }
      />
      {rows ? rows.map((row) => <MovieRow key={row.id} title={row.title} movies={row.movies} />) : <LoadingRow />}
    </>
  );
}

export default function Home() {
  const searching = useStore((s) => s.query.length >= 2);
  return searching ? <SearchResults /> : <HomeView />;
}
