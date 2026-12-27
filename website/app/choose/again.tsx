"use client";

import { useRouter } from "next/navigation";
import { useLayoutEffect, useState } from "react";
import { useLikedMovies } from "../likes/use-liked";
import { LoadingRow } from "../row";
import { ApiDown } from "../shell";
import { useStore } from "../store";
import Chooser from "./chooser";

/** "Choose again": the same steps as for a new visitor, starting with the current likes. */
export default function ChooseAgain() {
  const router = useRouter();
  const search = useStore((s) => s.search);
  const { movies, count, status } = useLikedMovies();
  const [visit, setVisit] = useState(0);
  // Next.js keeps a page that was left. The next visit must start with the likes of that moment
  useLayoutEffect(() => () => setVisit((n) => n + 1), []);

  if (status === "failed") return <ApiDown />;
  if (status === "loading" || movies.length < count) return <LoadingRow />;
  return (
    <Chooser
      key={visit}
      likes={movies}
      onDone={() => {
        search(""); // or the home page would still show the search results
        router.replace("/");
      }}
    />
  );
}
