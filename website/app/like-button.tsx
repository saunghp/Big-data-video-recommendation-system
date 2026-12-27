"use client";

import Favorite from "@mui/icons-material/Favorite";
import FavoriteBorder from "@mui/icons-material/FavoriteBorder";
import Button from "@mui/material/Button";
import { useLiked } from "./card";
import { useStore, type Movie } from "./store";

export default function LikeButton({ movie }: { movie: Movie }) {
  const liked = useLiked(movie);
  const like = useStore((s) => s.like);
  const unlike = useStore((s) => s.unlike);
  return (
    <Button
      variant="contained"
      size="large"
      sx={{ textShadow: "none" }}
      startIcon={liked ? <Favorite /> : <FavoriteBorder />}
      aria-label={liked ? "Liked. Remove like" : undefined}
      onClick={(e) => {
        if (e.detail > 1) return; // a double click would also undo the first click
        if (liked) unlike(movie);
        else like(movie);
      }}
    >
      {liked ? "Liked" : "Like"}
    </Button>
  );
}
