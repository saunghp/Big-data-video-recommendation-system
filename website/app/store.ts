import { create } from "zustand";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
export const NEW_USER = 900001; // not a MovieLens user, so has no ratings, so the API falls back to popular movies

export type Movie = {
  movie_id: number;
  title: string;
  year: number | null;
  genres: string[];
  tmdb_id: number | null;
  because?: string | null;
};
type Recommendations = {
  source: "live" | "als" | "popular";
  movies: Movie[];
  liked: number[];
};
type Status = "loading" | "ready" | "failed";

type State = {
  users: number[];
  userId: number;
  recs: Recommendations | null;
  recsStatus: Status;
  pending: number[]; // liked, but not in the recommendations yet
  message: string;

  picked: Movie | null;
  query: string;
  list: Movie[]; // similar movies or search results
  listStatus: Status;

  start: () => void;
  setUser: (userId: number) => void;
  search: (query: string) => Promise<void>;
  pick: (movie: Movie) => Promise<void>;
  back: () => void;
  like: (movie: Movie) => Promise<void>;
  resetLikes: () => Promise<void>;
  clearMessage: () => void;
};

async function call<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(API + path, options);
  if (!res.ok) throw new Error(`API returned ${res.status}`);
  return res.status === 204 ? (undefined as T) : res.json();
}

let polling = false;

export const useStore = create<State>((set, get) => {
  async function loadRecs() {
    const { userId } = get();
    try {
      const recs = await call<Recommendations>(`/users/${userId}/recommendations`);
      if (get().userId !== userId) return; // the user was switched meanwhile
      set((s) => ({
        recs,
        recsStatus: "ready",
        pending: s.pending.filter((id) => !recs.liked.includes(id)),
      }));
    } catch {
      if (get().userId === userId) set({ recsStatus: "failed" });
    }
  }

  // Spark needs a moment, so check every second until the new likes show up
  async function waitForUpdate() {
    if (polling) return;
    polling = true;
    for (let i = 0; i < 30 && get().pending.length > 0; i++) {
      await new Promise((done) => setTimeout(done, 1000));
      await loadRecs();
    }
    polling = false;
    if (get().pending.length > 0) {
      set({
        pending: [],
        message: "The update is taking too long. Check that step5_stream.py is running.",
      });
    }
  }

  // Used by search and similar movies. Ignores answers that arrive too late.
  async function loadList(load: () => Promise<Movie[]>, isCurrent: () => boolean) {
    set({ list: [], listStatus: "loading" });
    try {
      const list = await load();
      if (isCurrent()) set({ list, listStatus: "ready" });
    } catch {
      if (isCurrent()) set({ listStatus: "failed" });
    }
  }

  return {
    users: [1],
    userId: 1,
    recs: null,
    recsStatus: "loading",
    pending: [],
    message: "",
    picked: null,
    query: "",
    list: [],
    listStatus: "ready",

    start: () => {
      call<number[]>("/users?limit=50")
        .then((users) => set({ users }))
        .catch(() => {}); // loadRecs shows the error
      loadRecs();
    },

    setUser: (userId) => {
      set({ userId, recs: null, recsStatus: "loading", pending: [], picked: null, query: "", message: "" });
      loadRecs();
    },

    search: async (text) => {
      const query = text.trim();
      if (query === get().query) return;
      set({ query, picked: null });
      if (query.length < 2) return;
      await loadList(
        () => call<Movie[]>(`/movies?limit=24&q=${encodeURIComponent(query)}`),
        () => get().query === query && !get().picked,
      );
    },

    pick: async (movie) => {
      set({ picked: movie });
      await loadList(
        async () => (await call<{ similar: Movie[] }>(`/movies/${movie.movie_id}/similar?limit=12`)).similar,
        () => get().picked?.movie_id === movie.movie_id,
      );
    },

    back: () => set({ picked: null, query: "" }),

    like: async (movie) => {
      const { userId } = get();
      set((s) => ({ pending: [...s.pending, movie.movie_id], message: "" }));
      try {
        await call("/likes", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ user_id: userId, movie_id: movie.movie_id }),
        });
        if (get().userId === userId) waitForUpdate();
      } catch {
        set((s) => ({
          pending: s.pending.filter((id) => id !== movie.movie_id),
          message: "The like wasn't sent. Check that the API and Kafka are running.",
        }));
      }
    },

    resetLikes: async () => {
      try {
        await call(`/users/${get().userId}/likes`, { method: "DELETE" });
        await loadRecs();
      } catch {
        set({ message: "The likes weren't reset. Check that the API and Redis are running." });
      }
    },

    clearMessage: () => set({ message: "" }),
  };
});
