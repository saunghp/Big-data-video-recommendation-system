"use client";

import ArrowBack from "@mui/icons-material/ArrowBack";
import Favorite from "@mui/icons-material/Favorite";
import FavoriteBorder from "@mui/icons-material/FavoriteBorder";
import Search from "@mui/icons-material/Search";
import Alert from "@mui/material/Alert";
import AppBar from "@mui/material/AppBar";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Container from "@mui/material/Container";
import InputAdornment from "@mui/material/InputAdornment";
import LinearProgress from "@mui/material/LinearProgress";
import MenuItem from "@mui/material/MenuItem";
import Skeleton from "@mui/material/Skeleton";
import Snackbar from "@mui/material/Snackbar";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import Image from "next/image";
import { useEffect, useState } from "react";
import MovieCard, { SHADE, TEXT_SHADOW, useLiked } from "./card";
import Poster from "./poster";
import MovieRow, { LoadingRow } from "./row";
import { NEW_USER, useStore, type Movie } from "./store";

const HERO_SHADE = `linear-gradient(to right, rgba(20, 8, 14, 0.75), rgba(20, 8, 14, 0) 75%), ${SHADE}`;

function Header() {
  const { users, userId, setUser, search, query } = useStore();
  const [text, setText] = useState("");

  // Wait until typing pauses before searching
  useEffect(() => {
    const timer = setTimeout(() => search(text), 300);
    return () => clearTimeout(timer);
  }, [text, search]);

  // Clear the box when the search is closed from somewhere else
  useEffect(
    () => useStore.subscribe((now, before) => {
      if (before.query && !now.query) setText("");
    }),
    [],
  );

  return (
    <AppBar
      position="sticky"
      elevation={0}
      sx={{ bgcolor: "background.default", backgroundImage: "none", borderBottom: 1, borderColor: "divider" }}
    >
      <Container maxWidth="lg">
        <Stack direction="row" sx={{ py: 1.5, gap: 1.5, alignItems: "center", flexWrap: "wrap" }}>
          <Typography component="p" sx={{ fontSize: 20, fontWeight: 700, flexGrow: 1, width: { xs: "100%", sm: "auto" } }}>
            Video recommender
          </Typography>
          <TextField
            size="small"
            placeholder="Search movies"
            value={text}
            onChange={(e) => setText(e.target.value)}
            sx={{ width: { sm: 280 }, flexGrow: { xs: 1, sm: 0 }, flexBasis: { xs: 150, sm: "auto" } }}
            slotProps={{
              htmlInput: { "aria-label": "Search movies" },
              input: {
                type: "search",
                startAdornment: (
                  <InputAdornment position="start">
                    <Search fontSize="small" />
                  </InputAdornment>
                ),
              },
            }}
          />
          <TextField
            select
            size="small"
            value={userId}
            onChange={(e) => {
              if (query || text) setText("");
              setUser(Number(e.target.value));
            }}
            sx={{ width: 130 }}
            slotProps={{
              select: { SelectDisplayProps: { "aria-label": "Watching as" }, MenuProps: { sx: { maxHeight: 420 } } },
            }}
          >
            <MenuItem value={NEW_USER}>New user</MenuItem>
            {users.map((id) => (
              <MenuItem key={id} value={id}>
                User {id}
              </MenuItem>
            ))}
          </TextField>
        </Stack>
      </Container>
    </AppBar>
  );
}

function Hero({ movie }: { movie: Movie }) {
  const liked = useLiked(movie);
  const like = useStore((s) => s.like);
  const pick = useStore((s) => s.pick);
  const source = useStore((s) => s.recs?.source);
  const reason = movie.because
    ? `Because you liked ${movie.because}`
    : source === "popular"
      ? "The most rated movie"
      : "Your top match, based on people with similar taste";

  return (
    <Box
      component="section"
      sx={{
        position: "relative", overflow: "hidden", borderRadius: 2, display: "flex", alignItems: "flex-end",
        minHeight: { xs: 380, md: 440 },
      }}
    >
      <Poster movie={movie} sizes="(max-width: 1200px) 100vw, 1152px" eager />
      <Box sx={{ position: "absolute", inset: 0, background: HERO_SHADE }} />
      <Box sx={{ position: "relative", p: { xs: 3, md: 5 }, width: "100%", textShadow: TEXT_SHADOW }}>
        <Typography sx={{ mb: 1.5, fontWeight: 500 }}>{reason}</Typography>
        <Typography variant="h1" sx={{ maxWidth: "14ch", overflowWrap: "break-word" }}>
          {movie.title}
        </Typography>
        <Typography sx={{ mt: 2 }}>
          {[movie.year, ...movie.genres.slice(0, 3)].filter(Boolean).join(", ")}
        </Typography>
        <Stack direction="row" sx={{ mt: 3, gap: 1.5, flexWrap: "wrap" }}>
          <Button
            variant="contained"
            size="large"
            sx={{ textShadow: "none" }}
            startIcon={liked ? <Favorite /> : <FavoriteBorder />}
            disabled={liked}
            onClick={() => like(movie)}
          >
            {liked ? "Liked" : "Like"}
          </Button>
          <Button variant="outlined" size="large" color="inherit" onClick={() => pick(movie)}>
            See similar
          </Button>
        </Stack>
      </Box>
    </Box>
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

function ApiDown() {
  return (
    <Alert severity="error" variant="outlined">
      Can&apos;t reach the API. Start it with <code>uvicorn step4_api:app --reload</code>, then refresh this page.
    </Alert>
  );
}

/** Similar movies or search results. */
function ListView() {
  const { picked, query, list, listStatus, back } = useStore();
  return (
    <>
      <Button startIcon={<ArrowBack />} color="inherit" onClick={back} sx={{ mb: 2, ml: -1 }}>
        Back to your picks
      </Button>
      <Typography variant="h2" component="h1" sx={{ overflowWrap: "break-word" }}>
        {picked ? `Similar to ${picked.title}` : `Results for “${query}”`}
      </Typography>
      <Typography color="text.secondary" sx={{ mt: 0.5, mb: 4 }}>
        {picked ? "Movies liked by the same people" : "Choose a movie to see similar ones"}
      </Typography>
      {listStatus === "failed" ? (
        <ApiDown />
      ) : listStatus === "loading" ? (
        <Loading />
      ) : list.length === 0 ? (
        <Alert severity="info" variant="outlined">
          {picked
            ? "This movie has too few ratings to find similar ones."
            : "No movies match that title. Try a shorter word."}
        </Alert>
      ) : (
        <Movies movies={list} />
      )}
    </>
  );
}

function HomeView() {
  const { recs, recsStatus, rows, pending, resetLikes } = useStore();
  if (recsStatus === "failed") return <ApiDown />;
  if (!recs) {
    return (
      <>
        <Skeleton variant="rounded" sx={{ width: "100%", height: { xs: 380, md: 440 } }} />
        <LoadingRow />
      </>
    );
  }

  const [top, ...rest] = recs.movies;
  return (
    <>
      {top && <Hero key={top.movie_id} movie={top} />}
      <MovieRow
        title={recs.source === "popular" ? "Popular with everyone" : "Top picks"}
        movies={rest}
        action={
          recs.liked.length > 0 && (
            <Button color="inherit" onClick={resetLikes} disabled={pending.length > 0}>
              Reset likes
            </Button>
          )
        }
      />
      {rows ? rows.map((row) => <MovieRow key={row.id} title={row.title} movies={row.movies} />) : <LoadingRow />}
    </>
  );
}

/** TMDB asks for its logo and this exact sentence. */
function Credit() {
  return (
    <Container component="footer" maxWidth="lg" sx={{ pb: 5 }}>
      <Stack direction="row" sx={{ pt: 3, gap: 2, alignItems: "center", borderTop: 1, borderColor: "divider" }}>
        <Image src="/tmdb.svg" alt="TMDB" width={123} height={16} style={{ flexShrink: 0 }} />
        <Typography variant="body2" color="text.secondary">
          This product uses the TMDB API but is not endorsed or certified by TMDB.
        </Typography>
      </Stack>
    </Container>
  );
}

export default function Home() {
  const start = useStore((s) => s.start);
  const showList = useStore((s) => s.picked !== null || s.query.length >= 2);
  const updating = useStore((s) => s.pending.length > 0);
  const message = useStore((s) => s.message);
  const clearMessage = useStore((s) => s.clearMessage);
  const picked = useStore((s) => s.picked);

  useEffect(() => {
    start();
  }, [start]);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [picked]);

  return (
    <>
      <Header />
      {updating && (
        <LinearProgress aria-label="Updating your recommendations" sx={{ position: "fixed", top: 0, left: 0, right: 0, zIndex: 1200 }} />
      )}
      <Container component="main" maxWidth="lg" sx={{ py: { xs: 3, md: 4 }, pb: 10 }}>
        {showList ? <ListView /> : <HomeView />}
      </Container>
      <Credit />
      <Snackbar open={updating} message="Updating your recommendations…" />
      <Snackbar open={!!message} autoHideDuration={8000} onClose={(_, why) => why !== "clickaway" && clearMessage()}>
        <Alert severity="error" variant="filled" onClose={clearMessage}>
          {message}
        </Alert>
      </Snackbar>
    </>
  );
}
