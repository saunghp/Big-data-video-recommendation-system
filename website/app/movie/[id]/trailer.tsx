"use client";

import PlayArrow from "@mui/icons-material/PlayArrow";
import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import Link from "@mui/material/Link";
import { useLayoutEffect, useState } from "react";
import Poster from "../../poster";
import type { Movie } from "../../store";
import { shortTitle } from "../../title";

/** Nothing is loaded from YouTube until Play is pressed. */
export default function Trailer({ movie, youtubeId }: { movie: Movie; youtubeId: string }) {
  const [playing, setPlaying] = useState(false);

  // Next.js keeps a page in the background after you leave it, so stop the sound
  useLayoutEffect(() => () => setPlaying(false), []);

  return (
    <Box>
      <Box sx={{ position: "relative", aspectRatio: "16 / 9", borderRadius: 1, overflow: "hidden", bgcolor: "black" }}>
        {playing ? (
          <iframe
            ref={(el) => el?.focus()}
            src={`https://www.youtube-nocookie.com/embed/${youtubeId}?autoplay=1&rel=0`}
            title={`Trailer for ${shortTitle(movie.title)}`}
            allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
            referrerPolicy="strict-origin-when-cross-origin"
            style={{ position: "absolute", inset: 0, width: "100%", height: "100%", border: 0 }}
          />
        ) : (
          <ButtonBase
            onClick={() => setPlaying(true)}
            aria-label={`Play the trailer for ${shortTitle(movie.title)}`}
            sx={{
              position: "absolute", inset: 0, width: "100%", fontFamily: "inherit",
              "&.Mui-focusVisible": { outline: "3px solid", outlineColor: "primary.main", outlineOffset: -3 },
            }}
          >
            <Poster movie={movie} sizes="(max-width: 900px) 100vw, 660px" />
            <Box sx={{ position: "absolute", inset: 0, bgcolor: "rgba(20, 8, 14, 0.4)" }} />
            <Box
              sx={{
                position: "relative", display: "flex", alignItems: "center", gap: 1, py: 1.5, pl: 2, pr: 3,
                borderRadius: 99, bgcolor: "primary.main", color: "primary.contrastText", fontSize: 17, fontWeight: 600,
              }}
            >
              <PlayArrow /> Play trailer
            </Box>
          </ButtonBase>
        )}
      </Box>
      <Link
        href={`https://www.youtube.com/watch?v=${youtubeId}`}
        target="_blank"
        rel="noopener"
        variant="body2"
        color="text.secondary"
        sx={{ display: "inline-block", mt: 1 }}
      >
        Watch on YouTube
      </Link>
    </Box>
  );
}
