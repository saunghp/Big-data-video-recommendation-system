"use client";

import Favorite from "@mui/icons-material/Favorite";
import FavoriteBorder from "@mui/icons-material/FavoriteBorder";
import NotInterested from "@mui/icons-material/NotInterested";
import Undo from "@mui/icons-material/Undo";
import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import IconButton from "@mui/material/IconButton";
import Stack from "@mui/material/Stack";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import Link from "next/link";
import Poster from "./poster";
import { useStore, type Movie } from "./store";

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

/** `sizes` is how wide the card is on screen. */
export default function MovieCard({ movie, sizes }: { movie: Movie; sizes: string }) {
  const liked = useLiked(movie);
  const dismissed = useDismissed(movie);
  const like = useStore((s) => s.like);
  const setDismissed = useStore((s) => s.setDismissed);

  return (
    <Box component="article" sx={{ minWidth: 0 }}>
      <ButtonBase
        component={Link}
        href={`/movie/${movie.movie_id}`}
        aria-label={`More about ${movie.title}`}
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
        <Poster movie={movie} sizes={sizes} />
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
        <Box sx={{ display: "flex", flexShrink: 0 }}>
          <Tooltip title={dismissed ? "Undo not interested" : "Not interested"}>
            <span>
              <IconButton
                data-dismiss
                onClick={(e) => {
                  if (e.detail > 1) return; // a double click would also dismiss the next card
                  if (!dismissed) focusNeighbour(e.currentTarget);
                  setDismissed(movie, !dismissed);
                }}
                disabled={liked}
                aria-label={dismissed ? `Undo not interested in ${movie.title}` : `Not interested in ${movie.title}`}
                sx={{ width: 44, height: 44 }}
              >
                {dismissed ? <Undo /> : <NotInterested />}
              </IconButton>
            </span>
          </Tooltip>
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
        </Box>
      </Stack>
    </Box>
  );
}
