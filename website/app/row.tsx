"use client";

import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import Box from "@mui/material/Box";
import IconButton from "@mui/material/IconButton";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { useEffect, useId, useRef, useState } from "react";
import MovieCard from "./card";
import { useStore, type Movie } from "./store";

// Whole cards only: one to four, depending on the width of the row
const GAP = 20;
const CARDS = {
  "--cards": 1,
  "@container (min-width: 500px)": { "--cards": 2 },
  "@container (min-width: 760px)": { "--cards": 3 },
  "@container (min-width: 1020px)": { "--cards": 4 },
};
const CARD_WIDTH = `calc((100% - (var(--cards) - 1) * ${GAP}px) / var(--cards))`;
const HEADING = { fontSize: "clamp(1.3rem, 2.4vw, 1.65rem)" };

type Props = {
  title: string;
  movies: Movie[];
  genre?: string; // the row is about this genre
  viewOnly?: boolean; // for the demo profiles, which are not about this visitor
};

/** Movies that scroll sideways: swipe, use the arrows, or press Tab. */
export default function MovieRow({ title, movies, genre, viewOnly }: Props) {
  const dismissed = useStore((s) => s.dismissed);
  const visible = movies.filter((movie) => viewOnly || !dismissed.includes(movie.movie_id));
  const list = useRef<HTMLUListElement>(null);
  const [canScroll, setCanScroll] = useState({ left: false, right: false });
  const headingId = useId();

  function measure() {
    const el = list.current;
    if (!el) return;
    const left = el.scrollLeft > 4;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 4;
    setCanScroll((old) => (old.left === left && old.right === right ? old : { left, right }));
  }

  // Runs at the start, when the window is resized and when the movies change
  useEffect(() => {
    if (!list.current) return;
    const observer = new ResizeObserver(measure);
    observer.observe(list.current);
    return () => observer.disconnect();
  }, [movies, visible.length]);

  function scroll(direction: 1 | -1) {
    const el = list.current;
    if (!el) return;
    const { paddingLeft, paddingRight } = getComputedStyle(el);
    const width = el.clientWidth - parseFloat(paddingLeft) - parseFloat(paddingRight);
    el.scrollBy({ left: direction * (width + GAP) }); // the next full set of cards
  }

  return (
    <Box component="section" aria-labelledby={headingId} sx={{ mt: 4, containerType: "inline-size" }}>
      <Stack direction="row" sx={{ mb: 0.5, gap: 1, minHeight: 40, alignItems: "center" }}>
        <Typography id={headingId} variant="h2" sx={{ ...HEADING, flexGrow: 1, minWidth: 0, overflowWrap: "anywhere" }}>
          {title}
        </Typography>
        <Box sx={{ display: "flex", flexShrink: 0 }}>
          <IconButton onClick={() => scroll(-1)} disabled={!canScroll.left} aria-label={`Scroll ${title} left`}>
            <ChevronLeft />
          </IconButton>
          <IconButton onClick={() => scroll(1)} disabled={!canScroll.right} aria-label={`Scroll ${title} right`}>
            <ChevronRight />
          </IconButton>
        </Box>
      </Stack>
      <Box
        component="ul"
        role="list" // Safari drops the list role when the bullets are hidden
        ref={list}
        onScroll={measure}
        sx={{
          // The padding leaves room for the focus outline, which would be cut off
          ...CARDS, display: "flex", gap: `${GAP}px`, m: -1, p: 1, listStyle: "none", overflowX: "auto", scrollbarWidth: "none",
          scrollSnapType: "x mandatory", scrollPaddingInline: 8, scrollBehavior: "smooth",
          "@media (prefers-reduced-motion: reduce)": { scrollBehavior: "auto" },
        }}
      >
        {visible.map((movie) => (
          <Box component="li" key={movie.movie_id} sx={{ width: CARD_WIDTH, flexShrink: 0, scrollSnapAlign: "start" }}>
            <MovieCard movie={movie} genre={genre} viewOnly={viewOnly} sizes="(max-width: 548px) 100vw, (max-width: 808px) 50vw, 340px" />
          </Box>
        ))}
      </Box>
    </Box>
  );
}

export function LoadingRow() {
  return (
    <Box sx={{ mt: 4, containerType: "inline-size" }} aria-label="Loading movies">
      <Skeleton variant="text" sx={{ ...HEADING, width: 200, mb: 0.5 }} />
      <Stack direction="row" sx={{ ...CARDS, gap: `${GAP}px`, overflow: "hidden" }}>
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} variant="rounded" sx={{ width: CARD_WIDTH, height: "auto", aspectRatio: "16 / 9", flexShrink: 0 }} />
        ))}
      </Stack>
    </Box>
  );
}
