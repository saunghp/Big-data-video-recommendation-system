"use client";

import Box from "@mui/material/Box";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import type { ReactNode } from "react";
import { TEXT_SHADOW } from "./card";
import DismissButton from "./dismiss-button";
import LikeButton from "./like-button";
import Poster from "./poster";
import type { Movie } from "./store";
import { shortTitle } from "./title";

const SIDE_SHADE = "linear-gradient(to right, rgba(20, 8, 14, 0.7), rgba(20, 8, 14, 0) 80%)";
// This sits behind the text and grows with it, so every line stays readable on a bright photo
const TEXT_SHADE =
  "linear-gradient(to top, rgba(20, 8, 14, 0.9), rgba(20, 8, 14, 0.66) calc(100% - 72px), rgba(20, 8, 14, 0))";

type Props = {
  movie: Movie;
  reason?: string; // shown above the title
  extra?: ReactNode; // shown after the year and genres
  description?: ReactNode;
  children?: ReactNode; // buttons next to Like
};

/** The large picture at the top of the home page and of each movie's page. */
export default function Banner({ movie, reason, extra, description, children }: Props) {
  return (
    <Box
      component="section"
      sx={{
        position: "relative", overflow: "hidden", borderRadius: 2, display: "flex", alignItems: "flex-end",
        minHeight: { xs: 460, md: 440 },
      }}
    >
      <Poster key={movie.movie_id} movie={movie} sizes="(max-width: 1200px) 100vw, 1152px" eager />
      <Box sx={{ position: "absolute", inset: 0, background: SIDE_SHADE }} />
      <Box
        sx={{ position: "relative", px: { xs: 3, md: 5 }, pb: { xs: 3, md: 5 }, pt: 9, width: "100%", background: TEXT_SHADE, textShadow: TEXT_SHADOW }}
      >
        {reason && <Typography sx={{ mb: 1.5, fontWeight: 500 }}>{reason}</Typography>}
        <Typography variant="h1" sx={{ maxWidth: "16ch", overflowWrap: "break-word" }}>
          {shortTitle(movie.title)}
        </Typography>
        <Typography sx={{ mt: 2 }}>
          {[movie.year, ...movie.genres.slice(0, 3)].filter(Boolean).join(", ")}
          {extra}
        </Typography>
        {description}
        <Stack direction="row" sx={{ mt: 3, gap: 1.5, flexWrap: "wrap" }}>
          <LikeButton movie={movie} />
          <DismissButton movie={movie} />
          {children}
        </Stack>
      </Box>
    </Box>
  );
}
