import { useEffect } from "react";
import { likedIds, useStore, type LikedMovie } from "../store";

/** The movies that the guest likes, newest first, including clicks that Spark has not saved yet. */
export function useLikedMovies() {
  const { recs, recsStatus, pending, likes, likesFailed, loadLikes } = useStore();
  const saved = recs?.liked.join();
  useEffect(() => {
    if (saved) loadLikes(); // again whenever Spark has saved or removed a like
  }, [saved, loadLikes]);

  const liked = likedIds({ recs, pending });
  const loaded = likes ?? [];
  // Likes that Spark has not saved yet are only known here
  const fresh = pending
    .filter((change) => change.liked && !loaded.some((movie) => movie.movie_id === change.movie.movie_id))
    .map((change): LikedMovie => ({ ...change.movie, liked_at: change.likedAt ?? 0 }));
  const movies = [...fresh, ...loaded]
    .filter((movie) => liked.has(movie.movie_id))
    .sort((a, b) => b.liked_at - a.liked_at);

  const failed = recsStatus === "failed" || (likesFailed && !likes);
  const loading = !recs || (movies.length === 0 && (liked.size > 0 || (recs.refreshing && pending.length === 0)));
  const status = failed ? "failed" : loading ? "loading" : "ready";
  return { movies, count: liked.size, status };
}
