"use client";

import Box from "@mui/material/Box";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import type { ReactNode } from "react";
import { SHADE, TEXT_SHADOW } from "./card";
import DismissButton from "./dismiss-button";
import LikeButton from "./like-button";
import Poster from "./poster";
import type { Movie } from "./store";

const BANNER_SHADE = `linear-gradient(to right, rgba(20, 8, 14, 0.75), rgba(20, 8, 14, 0) 75%), ${SHADE}`;

type Props = {
  movie: Movie;
  reason?: string; // shown above the title
  extra?: ReactNode; // shown after the year and genres
  children?: ReactNode; // buttons next to Like
};

/** The large picture at the top of the home page and of each movie's page. */
export default function Banner({ movie, reason, extra, children }: Props) {
  return (
    <Box
      component="section"
      sx={{
        position: "relative", overflow: "hidden", borderRadius: 2, display: "flex", alignItems: "flex-end",
        minHeight: { xs: 380, md: 440 },
      }}
    >
      <Poster key={movie.movie_id} movie={movie} sizes="(max-width: 1200px) 100vw, 1152px" eager />
      <Box sx={{ position: "absolute", inset: 0, background: BANNER_SHADE }} />
      <Box sx={{ position: "relative", p: { xs: 3, md: 5 }, width: "100%", textShadow: TEXT_SHADOW }}>
        {reason && <Typography sx={{ mb: 1.5, fontWeight: 500 }}>{reason}</Typography>}
        <Typography variant="h1" sx={{ maxWidth: "14ch", overflowWrap: "break-word" }}>
          {movie.title}
        </Typography>
        <Typography sx={{ mt: 2 }}>
          {[movie.year, ...movie.genres.slice(0, 3)].filter(Boolean).join(", ")}
          {extra}
        </Typography>
        <Stack direction="row" sx={{ mt: 3, gap: 1.5, flexWrap: "wrap" }}>
          <LikeButton movie={movie} />
          <DismissButton movie={movie} />
          {children}
        </Stack>
      </Box>
    </Box>
  );
}
