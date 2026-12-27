"use client";

import Favorite from "@mui/icons-material/Favorite";
import FavoriteBorder from "@mui/icons-material/FavoriteBorder";
import NotInterested from "@mui/icons-material/NotInterested";
import Undo from "@mui/icons-material/Undo";
import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import IconButton from "@mui/material/IconButton";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import Link from "next/link";
import Poster from "./poster";
import { useStore, type Movie } from "./store";
import { shortTitle } from "./title";

// Dark enough to keep white text readable on bright photos
export const SHADE = "linear-gradient(to top, rgba(20, 8, 14, 0.9), rgba(20, 8, 14, 0.6) 50%, rgba(20, 8, 14, 0) 95%)";
export const TEXT_SHADOW = "0 1px 10px rgba(20, 8, 14, 0.7)";

export function useLiked(movie: Movie) {
  return useStore(
    (s) => s.pending.includes(movie.movie_id) || !!s.recs?.liked.includes(movie.movie_id),
  );
}

export function useDismissed(movie: Movie) {
  return useStore((s) => s.dismissed.includes(movie.movie_id));
}

/** A dismissed card leaves its row, so move the keyboard focus to the card next to it. */
function focusNeighbour(button: HTMLElement) {
  const item = button.closest("li");
  const neighbour = item?.nextElementSibling ?? item?.previousElementSibling;
  const target = neighbour?.querySelector<HTMLElement>("[data-dismiss]:enabled") ?? neighbour?.querySelector("a");
  target?.focus({ preventScroll: true });
}

// With a mouse, the buttons show on hover or keyboard focus. On touch screens they always show.
const ACTIONS = {
  position: "absolute", top: 6, right: 6, display: "flex", gap: 0.75,
  "@media (hover: hover) and (pointer: fine)": {
    "& button:not([data-stay])": { opacity: 0, transition: "opacity 150ms" },
    "article:hover & button, article:has(:focus-visible) & button": { opacity: 1 },
  },
};
const ACTION = {
  width: 44, height: 44, color: "text.primary", bgcolor: "rgba(20, 8, 14, 0.75)",
  "&:hover": { bgcolor: "rgba(20, 8, 14, 0.95)" },
  "&.Mui-focusVisible": { outline: "3px solid", outlineColor: "primary.main" },
  "&.Mui-disabled": { bgcolor: "rgba(20, 8, 14, 0.75)" },
};

type Props = {
  movie: Movie;
  sizes: string; // how wide the card is on screen
  genre?: string; // named first, for a row about this genre
};

export default function MovieCard({ movie, sizes, genre }: Props) {
  const liked = useLiked(movie);
  const dismissed = useDismissed(movie);
  const like = useStore((s) => s.like);
  const setDismissed = useStore((s) => s.setDismissed);
  const title = shortTitle(movie.title);
  const genres = genre ? [genre, ...movie.genres.filter((g) => g !== genre)] : movie.genres;

  return (
    <Box
      component="article"
      sx={{
        minWidth: 0,
        "& a svg, & a img": { transition: "transform 400ms cubic-bezier(0.2, 0.8, 0.2, 1), opacity 300ms" },
        "&:hover a svg, &:hover a img": { transform: "scale(1.06)" },
        "@media (prefers-reduced-motion: reduce)": {
          "& a svg, & a img": { transition: "none" }, "&:hover a svg, &:hover a img": { transform: "none" },
        },
      }}
    >
      <Box sx={{ position: "relative" }}>
        <ButtonBase
          component={Link}
          href={`/movie/${movie.movie_id}`}
          aria-label={`More about ${title}`}
          sx={{
            position: "relative", display: "flex", width: "100%", aspectRatio: "16 / 9", overflow: "hidden",
            borderRadius: 1, alignItems: "flex-end", justifyContent: "flex-start", textAlign: "left",
            "&.Mui-focusVisible": { outline: "3px solid", outlineColor: "primary.main", outlineOffset: 3 },
          }}
        >
          <Poster movie={movie} sizes={sizes} />
          <Box sx={{ position: "absolute", inset: 0, background: SHADE }} />
          <Typography
            component="h3"
            sx={{
              position: "relative", mx: 2, mb: 1.5, textShadow: TEXT_SHADOW, fontSize: 20, fontWeight: 650, lineHeight: 1.15,
              overflowWrap: "anywhere", display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden",
            }}
          >
            {title}
          </Typography>
        </ButtonBase>
        <Box sx={ACTIONS}>
          <Tooltip title={dismissed ? "Undo not interested" : "Not interested"}>
            <span>
              <IconButton
                data-dismiss
                data-stay={dismissed || undefined}
                onClick={(e) => {
                  if (e.detail > 1) return; // a double click would also dismiss the next card
                  if (!dismissed) focusNeighbour(e.currentTarget);
                  setDismissed(movie, !dismissed);
                }}
                disabled={liked}
                aria-label={dismissed ? `Undo not interested in ${title}` : `Not interested in ${title}`}
                sx={ACTION}
              >
                {dismissed ? <Undo /> : <NotInterested />}
              </IconButton>
            </span>
          </Tooltip>
          <Tooltip title={liked ? "Liked" : "Like"}>
            <span>
              <IconButton
                data-stay={liked || undefined}
                onClick={() => like(movie)}
                disabled={liked}
                aria-label={liked ? `Liked ${title}` : `Like ${title}`}
                sx={{ ...ACTION, "&.Mui-disabled": { ...ACTION["&.Mui-disabled"], color: "primary.main" } }}
              >
                {liked ? <Favorite /> : <FavoriteBorder />}
              </IconButton>
            </span>
          </Tooltip>
        </Box>
      </Box>
      <Typography variant="body2" sx={{ mt: 1 }}>
        {[movie.year, ...genres.slice(0, 2)].filter(Boolean).join(", ")}
      </Typography>
      {movie.because && (
        <Typography variant="body2" color="text.secondary">
          Because you liked {shortTitle(movie.because)}
        </Typography>
      )}
    </Box>
  );
}
