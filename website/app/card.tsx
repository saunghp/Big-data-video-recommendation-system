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
import { likedIds, useStore, type Movie } from "./store";
import { shortTitle } from "./title";

// Dark enough to keep white text readable on bright photos
export const SHADE = "linear-gradient(to top, rgba(20, 8, 14, 0.9), rgba(20, 8, 14, 0.6) 50%, rgba(20, 8, 14, 0) 95%)";
export const TEXT_SHADOW = "0 1px 10px rgba(20, 8, 14, 0.7)";

export function useLiked(movie: Movie) {
  return useStore((s) => likedIds(s).has(movie.movie_id));
}

/** A liked movie can't be dismissed. A removed like counts until Spark has finished removing it. */
export function useCanDismiss(movie: Movie) {
  const liked = useLiked(movie);
  const changing = useStore((s) => s.pending.some((change) => change.movie.movie_id === movie.movie_id));
  return !liked && !changing;
}

export function useDismissed(movie: Movie) {
  return useStore((s) => s.dismissed.includes(movie.movie_id));
}

/** The card is about to leave its list, so move the keyboard focus to the one next to it. */
function focusNeighbour(button: HTMLElement, kind: "dismiss" | "like") {
  const item = button.closest("li");
  const neighbour = item?.nextElementSibling ?? item?.previousElementSibling;
  const target = neighbour?.querySelector<HTMLElement>(`[data-${kind}]:enabled`) ?? neighbour?.querySelector("a");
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
  leaves?: boolean; // removing the like takes the card out of the list
  viewOnly?: boolean; // no buttons, for the demo profiles
};

export default function MovieCard({ movie, sizes, genre, leaves, viewOnly }: Props) {
  const liked = useLiked(movie);
  const dismissed = useDismissed(movie);
  const canDismiss = useCanDismiss(movie);
  const like = useStore((s) => s.like);
  const unlike = useStore((s) => s.unlike);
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
        {!viewOnly && (
          <Box sx={ACTIONS}>
            <Tooltip title={dismissed ? "Undo not interested" : "Not interested"}>
              <span>
                <IconButton
                  data-dismiss
                  data-stay={dismissed || undefined}
                  onClick={(e) => {
                    if (e.detail > 1) return; // a double click would also dismiss the next card
                    if (!dismissed) focusNeighbour(e.currentTarget, "dismiss");
                    setDismissed(movie, !dismissed);
                  }}
                  disabled={!canDismiss}
                  aria-label={dismissed ? `Undo not interested in ${title}` : `Not interested in ${title}`}
                  sx={ACTION}
                >
                  {dismissed ? <Undo /> : <NotInterested />}
                </IconButton>
              </span>
            </Tooltip>
            <Tooltip title={liked ? "Remove like" : "Like"}>
              <span>
                <IconButton
                  data-like
                  data-stay={liked || undefined}
                  onClick={(e) => {
                    if (e.detail > 1) return; // a double click would also undo the first click
                    if (liked && leaves) focusNeighbour(e.currentTarget, "like");
                    if (liked) unlike(movie);
                    else like(movie);
                  }}
                  aria-label={liked ? `Remove like of ${title}` : `Like ${title}`}
                  sx={{ ...ACTION, color: liked ? "primary.main" : ACTION.color }}
                >
                  {liked ? <Favorite /> : <FavoriteBorder />}
                </IconButton>
              </span>
            </Tooltip>
          </Box>
        )}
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
