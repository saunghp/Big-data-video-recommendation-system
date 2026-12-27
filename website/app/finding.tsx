"use client";

import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import CircularProgress from "@mui/material/CircularProgress";
import Snackbar from "@mui/material/Snackbar";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { useEffect, useRef } from "react";
import MovieCard from "./card";
import { grid, GRID_SIZES } from "./grid";
import { LoadingRow } from "./row";
import { ApiDown } from "./shell";
import { useStore } from "./store";

/** After choosing movies, until the list is there. Shows top rated movies if that takes too long. */
export default function Finding() {
  const finding = useStore((s) => s.finding);
  const showFound = useStore((s) => s.showFound);
  const dismissed = useStore((s) => s.dismissed);
  const busy = useStore((s) => !!s.undo || !!s.message); // another message is in the same place
  const heading = useRef<HTMLHeadingElement>(null);
  const slow = finding?.slow;

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, []);

  return (
    <>
      <Stack
        role="status"
        sx={slow ? { mb: 4 } : { minHeight: 440, alignItems: "center", justifyContent: "center", textAlign: "center" }}
      >
        {!slow && <CircularProgress aria-hidden sx={{ mb: 3 }} />}
        <Typography ref={heading} tabIndex={-1} variant="h2" component="h1" sx={{ outline: "none" }}>
          {slow ? "Top rated movies for now" : "Finding movies for you"}
        </Typography>
        {slow && (
          <Typography color="text.secondary" sx={{ mt: 1.5, maxWidth: "60ch", lineHeight: 1.6 }}>
            Your own list is taking longer than usual. You can look around here until it is ready.
          </Typography>
        )}
      </Stack>
      {slow && !finding?.instead && <LoadingRow />}
      {slow && finding?.instead?.length === 0 && <ApiDown />}
      {slow && (
        <Box component="ul" sx={{ ...grid, m: 0, p: 0, listStyle: "none" }}>
          {finding?.instead
            ?.filter((movie) => !dismissed.includes(movie.movie_id))
            .map((movie) => (
              <Box component="li" key={movie.movie_id} sx={{ minWidth: 0 }}>
                <MovieCard movie={movie} sizes={GRID_SIZES} />
              </Box>
            ))}
        </Box>
      )}
      <Snackbar
        open={!!finding?.ready && !busy}
        message="Your movies are ready"
        action={
          <Button
            size="small"
            color="inherit"
            onClick={() => {
              showFound();
              window.scrollTo(0, 0);
            }}
          >
            Show
          </Button>
        }
      />
    </>
  );
}
