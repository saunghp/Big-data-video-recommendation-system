"use client";

import ArrowBack from "@mui/icons-material/ArrowBack";
import Favorite from "@mui/icons-material/Favorite";
import FavoriteBorder from "@mui/icons-material/FavoriteBorder";
import Search from "@mui/icons-material/Search";
import Alert from "@mui/material/Alert";
import AppBar from "@mui/material/AppBar";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import ButtonBase from "@mui/material/ButtonBase";
import Container from "@mui/material/Container";
import IconButton from "@mui/material/IconButton";
import InputAdornment from "@mui/material/InputAdornment";
import LinearProgress from "@mui/material/LinearProgress";
import MenuItem from "@mui/material/MenuItem";
import Skeleton from "@mui/material/Skeleton";
import Snackbar from "@mui/material/Snackbar";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import Image from "next/image";
import { useEffect, useState } from "react";
import Poster from "./poster";
import { NEW_USER, useStore, type Movie } from "./store";

// Dark enough to keep white text readable on bright photos
const SHADE = "linear-gradient(to top, rgba(20, 8, 14, 0.9), rgba(20, 8, 14, 0.6) 50%, rgba(20, 8, 14, 0) 95%)";
const HERO_SHADE = `linear-gradient(to right, rgba(20, 8, 14, 0.75), rgba(20, 8, 14, 0) 75%), ${SHADE}`;
const TEXT_SHADOW = "0 1px 10px rgba(20, 8, 14, 0.7)";

function useLiked(movie: Movie) {
  return useStore(
    (s) => s.pending.includes(movie.movie_id) || !!s.recs?.liked.includes(movie.movie_id),
  );
}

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

function MovieCard({ movie }: { movie: Movie }) {
  const liked = useLiked(movie);
  const like = useStore((s) => s.like);
  const pick = useStore((s) => s.pick);

  return (
    <Box component="article" sx={{ minWidth: 0 }}>
      <ButtonBase
        onClick={() => pick(movie)}
        aria-label={`See movies similar to ${movie.title}`}
        sx={{
          position: "relative", display: "flex", width: "100%", aspectRatio: "16 / 9", overflow: "hidden",
          borderRadius: 1, alignItems: "flex-end", justifyContent: "flex-start", textAlign: "left",
          "& svg, & img": { transition: "transform 400ms cubic-bezier(0.2, 0.8, 0.2, 1), opacity 300ms" },
          "&:hover svg, &:hover img": { transform: "scale(1.06)" },
          "&.Mui-focusVisible": { outline: "3px solid", outlineColor: "primary.main", outlineOffset: 3 },
          "@media (prefers-reduced-motion: reduce)": {
            "& svg, & img": { transition: "none" }, "&:hover svg, &:hover img": { transform: "none" },
          },
        }}
      >
        <Poster movie={movie} sizes="(max-width: 600px) 100vw, (max-width: 900px) 50vw, 380px" />
        <Box sx={{ position: "absolute", inset: 0, background: SHADE }} />
        <Typography
          component="h3"
          sx={{
            position: "relative", p: 2, textShadow: TEXT_SHADOW, fontSize: 21, fontWeight: 650, lineHeight: 1.15, overflowWrap: "anywhere",
            display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden",
          }}
        >
          {movie.title}
        </Typography>
      </ButtonBase>
      <Stack direction="row" sx={{ mt: 1, gap: 1, alignItems: "flex-start", justifyContent: "space-between" }}>
        <Box sx={{ minWidth: 0, pt: 0.5 }}>
          <Typography variant="body2">
            {[movie.year, ...movie.genres.slice(0, 2)].filter(Boolean).join(", ")}
          </Typography>
          {movie.because && (
            <Typography variant="body2" color="text.secondary">
              Because you liked {movie.because}
            </Typography>
          )}
        </Box>
        <Tooltip title={liked ? "Liked" : "Like"}>
          <span>
            <IconButton
              onClick={() => like(movie)}
              disabled={liked}
              aria-label={liked ? `Liked ${movie.title}` : `Like ${movie.title}`}
              sx={{ width: 44, height: 44, "&.Mui-disabled": { color: "primary.main" } }}
            >
              {liked ? <Favorite /> : <FavoriteBorder />}
            </IconButton>
          </span>
        </Tooltip>
      </Stack>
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
        <MovieCard key={movie.movie_id} movie={movie} />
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
  const { recs, recsStatus, userId, pending, resetLikes } = useStore();
  if (recsStatus === "failed") return <ApiDown />;
  if (!recs) return <Loading />;

  const [top, ...rest] = recs.movies;
  const heading =
    recs.source === "live"
      ? "Updated from your latest likes"
      : recs.source === "popular"
        ? "Popular with everyone"
        : userId === NEW_USER
          ? "More for you"
          : `More for user ${userId}`;
  return (
    <>
      {top && <Hero key={top.movie_id} movie={top} />}
      <Stack
        direction="row"
        sx={{ mt: 6, mb: 3, gap: 2, minHeight: 44, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}
      >
        <Typography variant="h2">{heading}</Typography>
        {recs.liked.length > 0 && (
          <Button color="inherit" onClick={resetLikes} disabled={pending.length > 0}>
            Reset likes
          </Button>
        )}
      </Stack>
      <Movies movies={rest} />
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
