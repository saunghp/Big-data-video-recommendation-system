"use client";

import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import Box from "@mui/material/Box";
import IconButton from "@mui/material/IconButton";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import MovieCard from "./card";
import { useStore, type Movie } from "./store";

const CARD_WIDTH = { xs: "72vw", sm: 280 };

/** Movies that scroll sideways: swipe, use the arrows, or press Tab. */
export default function MovieRow({ title, movies, action }: { title: string; movies: Movie[]; action?: ReactNode }) {
  const dismissed = useStore((s) => s.dismissed);
  const visible = movies.filter((movie) => !dismissed.includes(movie.movie_id));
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
    list.current?.scrollBy({ left: direction * list.current.clientWidth * 0.85 });
  }

  return (
    <Box component="section" aria-labelledby={headingId} sx={{ mt: 5 }}>
      <Stack direction="row" sx={{ mb: 1, gap: 1, minHeight: 44, alignItems: "center" }}>
        <Typography id={headingId} variant="h2" sx={{ flexGrow: 1, minWidth: 0, overflowWrap: "anywhere" }}>
          {title}
        </Typography>
        {action}
        <Box sx={{ display: { xs: "none", sm: "flex" }, flexShrink: 0 }}>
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
          display: "flex", gap: 2.5, m: -1, p: 1, listStyle: "none", overflowX: "auto", scrollbarWidth: "none",
          scrollSnapType: "x proximity", scrollPaddingInline: 8, scrollBehavior: "smooth",
          "@media (prefers-reduced-motion: reduce)": { scrollBehavior: "auto" },
        }}
      >
        {visible.map((movie) => (
          <Box component="li" key={movie.movie_id} sx={{ width: CARD_WIDTH, flexShrink: 0, scrollSnapAlign: "start" }}>
            <MovieCard movie={movie} sizes="(max-width: 600px) 72vw, 280px" />
          </Box>
        ))}
      </Box>
    </Box>
  );
}

export function LoadingRow() {
  return (
    <Box sx={{ mt: 5 }} aria-label="Loading movies">
      <Skeleton variant="text" sx={{ width: 220, fontSize: 32, mb: 1 }} />
      <Stack direction="row" sx={{ gap: 2.5, overflow: "hidden" }}>
        {Array.from({ length: 5 }, (_, i) => (
          <Skeleton key={i} variant="rounded" sx={{ width: CARD_WIDTH, height: "auto", aspectRatio: "16 / 9", flexShrink: 0 }} />
        ))}
      </Stack>
    </Box>
  );
}
