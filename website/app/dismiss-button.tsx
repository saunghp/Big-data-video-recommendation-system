"use client";

import NotInterested from "@mui/icons-material/NotInterested";
import Undo from "@mui/icons-material/Undo";
import Button from "@mui/material/Button";
import { useCanDismiss, useDismissed } from "./card";
import { useStore, type Movie } from "./store";

export default function DismissButton({ movie }: { movie: Movie }) {
  const canDismiss = useCanDismiss(movie);
  const dismissed = useDismissed(movie);
  const setDismissed = useStore((s) => s.setDismissed);
  return (
    <Button
      variant="outlined"
      size="large"
      color="inherit"
      startIcon={dismissed ? <Undo /> : <NotInterested />}
      disabled={!canDismiss}
      onClick={(e) => {
        if (e.detail > 1) return; // a double click would also dismiss the movie that comes next
        setDismissed(movie, !dismissed);
      }}
    >
      {dismissed ? "Undo not interested" : "Not interested"}
    </Button>
  );
}
