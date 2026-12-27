"use client";

import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogContentText from "@mui/material/DialogContentText";
import DialogTitle from "@mui/material/DialogTitle";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import Link from "next/link";
import { useState } from "react";
import MovieCard from "../card";
import { grid, GRID_SIZES } from "../grid";
import { ApiDown } from "../shell";
import { useStore } from "../store";
import { useLikedMovies } from "./use-liked";

function ResetChoices() {
  const deleteData = useStore((s) => s.deleteData);
  const [asking, setAsking] = useState(false);
  const [deleting, setDeleting] = useState(false);
  return (
    <>
      <Button color="inherit" onClick={() => setAsking(true)}>
        Reset choices
      </Button>
      <Dialog open={asking} onClose={() => !deleting && setAsking(false)} aria-labelledby="reset-title">
        <DialogTitle id="reset-title">Reset your choices?</DialogTitle>
        <DialogContent>
          <DialogContentText>
            This deletes your likes, the movies you hid and your recommendations. It can&apos;t be undone.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button color="inherit" disabled={deleting} onClick={() => setAsking(false)}>
            Cancel
          </Button>
          <Button
            variant="contained"
            disabled={deleting}
            onClick={async () => {
              setDeleting(true);
              await deleteData(); // a message says so if it fails
              setDeleting(false);
              setAsking(false);
            }}
          >
            Reset choices
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

function Loading() {
  return (
    <Box sx={grid} aria-label="Loading your likes">
      {Array.from({ length: 3 }, (_, i) => (
        <Skeleton key={i} variant="rounded" sx={{ width: "100%", height: "auto", aspectRatio: "16 / 9" }} />
      ))}
    </Box>
  );
}

export default function LikesView() {
  const dismissed = useStore((s) => s.dismissed);
  const { movies, count, status } = useLikedMovies();
  if (status === "failed") return <ApiDown />;

  return (
    <>
      <Stack direction="row" sx={{ mb: 3, columnGap: 2, rowGap: 1.5, minHeight: 40, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between" }}>
        <Typography variant="h2" component="h1">
          My likes
        </Typography>
        <Stack direction="row" sx={{ gap: 1 }}>
          {count > 0 && (
            <Button component={Link} href="/choose" variant="outlined" color="inherit">
              Choose again
            </Button>
          )}
          {(count > 0 || dismissed.length > 0) && <ResetChoices />}
        </Stack>
      </Stack>
      {status === "loading" ? (
        <Loading />
      ) : movies.length === 0 ? (
        <>
          <Typography color="text.secondary" sx={{ mb: 3, maxWidth: "60ch", lineHeight: 1.6 }}>
            You haven&apos;t liked any movies yet. Press the heart on a movie you enjoy, and your recommendations will
            follow your taste.
          </Typography>
          <Button component={Link} href="/choose" variant="contained" size="large">
            Choose movies you like
          </Button>
        </>
      ) : (
        <Box component="ul" sx={{ ...grid, m: 0, p: 0, listStyle: "none" }}>
          {movies.map((movie) => (
            <Box component="li" key={movie.movie_id} sx={{ minWidth: 0 }}>
              <MovieCard movie={{ ...movie, because: null }} sizes={GRID_SIZES} leaves />
            </Box>
          ))}
        </Box>
      )}
    </>
  );
}
