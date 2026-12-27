"use client";

import Image, { type ImageLoaderProps } from "next/image";
import { useState } from "react";
import type { Movie } from "./store";

// Two colours per genre: background and shape
const COLOURS: Record<string, [string, string]> = {
  Action: ["#8f2a1d", "#e2673f"],
  Adventure: ["#0f5a50", "#3fa68c"],
  Animation: ["#8a4a0c", "#e0963a"],
  Children: ["#8a4a0c", "#e0963a"],
  Comedy: ["#8c2f58", "#e0749b"],
  Crime: ["#34384c", "#6f7a9c"],
  Documentary: ["#3f5a30", "#86a765"],
  Drama: ["#234a86", "#6595d6"],
  Fantasy: ["#573085", "#a479d6"],
  Horror: ["#4d1424", "#a8324c"],
  Mystery: ["#34384c", "#6f7a9c"],
  Romance: ["#8c2f58", "#e0749b"],
  "Sci-Fi": ["#2f388f", "#7683e6"],
  Thriller: ["#26424f", "#5b94a8"],
};

/** Picks the smallest TMDB image that is wide enough. */
function artworkUrl({ src, width }: ImageLoaderProps) {
  return `${src}?w=${width <= 300 ? 300 : width <= 780 ? 780 : 1280}`;
}

type Props = {
  movie: Movie;
  sizes: string; // how wide the image is on screen, so the browser can choose a file
  eager?: boolean; // load right away, for the image at the top of the page
};

/** The movie's photo from TMDB, on top of drawn artwork that shows until it loads or if there is none. */
export default function Poster({ movie, sizes, eager = false }: Props) {
  const [photo, setPhoto] = useState<"loading" | "ready" | "failed">("loading");

  return (
    <>
      <Artwork movie={movie} />
      {movie.tmdb_id && photo !== "failed" && (
        <Image
          loader={artworkUrl}
          src={`/api/artwork/${movie.tmdb_id}`}
          alt=""
          fill
          sizes={sizes}
          loading={eager ? "eager" : "lazy"}
          fetchPriority={eager ? "high" : "auto"}
          onLoad={() => setPhoto("ready")}
          onError={() => setPhoto("failed")}
          style={{ objectFit: "cover", opacity: photo === "ready" ? 1 : 0 }}
        />
      )}
    </>
  );
}

/** Abstract artwork drawn from the movie's id and genre, so it never changes. */
function Artwork({ movie }: { movie: Movie }) {
  const [back, shape] = COLOURS[movie.genres[0]] ?? ["#4a3a42", "#927782"];
  const seed = (movie.movie_id * 2654435761) % 4294967296;
  const x = 170 + (seed % 110);
  const y = 40 + ((seed >> 5) & 63);
  const kind = Math.floor(seed / 97) % 4;

  return (
    <svg
      viewBox="0 0 320 180"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
      style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}
    >
      <rect width="320" height="180" fill={back} />
      {kind === 0 && <circle cx={x} cy={y} r="66" fill={shape} />}
      {kind === 1 &&
        [0, 1, 2, 3, 4].map((i) => (
          <rect key={i} x={x - 40 + i * 34} y="-60" width="15" height="300" fill={shape}
            transform={`rotate(24 ${x} 90)`} />
        ))}
      {kind === 2 &&
        [92, 68, 44, 20].map((r) => (
          <circle key={r} cx={x + 20} cy={y} r={r} fill="none" stroke={shape} strokeWidth="11" />
        ))}
      {kind === 3 && (
        <>
          <path d={`M${x - 90} 180 L${x} ${y} L${x + 90} 180Z`} fill={shape} />
          <circle cx={x + 62} cy="38" r="17" fill={shape} />
        </>
      )}
    </svg>
  );
}
