import { create } from "zustand";
import { API } from "./api";

const SAVED_USER = "userId"; // the browser remembers who is watching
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
export type Row = { id: string; title: string; movies: Movie[] };
type Status = "loading" | "ready" | "failed";

type State = {
  users: number[];
  userId: number;
  recs: Recommendations | null;
  recsStatus: Status;
  rows: Row[] | null; // null while loading
  pending: number[]; // liked, but not in the recommendations yet
  message: string;

  query: string;
  list: Movie[]; // search results
  listStatus: Status;

  start: () => void;
  setUser: (userId: number) => void;
  search: (query: string) => Promise<void>;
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
let rowsRequest = 0;

export const useStore = create<State>((set, get) => {
  // Keeps the old rows if this fails. The top picks work without them.
  async function loadRows() {
    const request = ++rowsRequest;
    const rows = await call<Row[]>(`/users/${get().userId}/rows`).catch(() => get().rows ?? []);
    if (request === rowsRequest) set({ rows }); // ignore answers that arrive too late
  }

  async function loadRecs() {
    const { userId } = get();
    try {
      const recs = await call<Recommendations>(`/users/${userId}/recommendations`);
      if (get().userId !== userId) return; // the user was switched meanwhile
      const ids = (r: Recommendations | null) => r && `${r.movies.map((m) => m.movie_id)}|${r.liked}`;
      const changed = ids(recs) !== ids(get().recs);
      set((s) => ({
        recs,
        recsStatus: "ready",
        pending: s.pending.filter((id) => !recs.liked.includes(id)),
      }));
      if (changed) loadRows();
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

  return {
    users: [1],
    userId: 1,
    recs: null,
    recsStatus: "loading",
    rows: null,
    pending: [],
    message: "",
    query: "",
    list: [],
    listStatus: "ready",

    start: () => {
      const saved = Number(localStorage.getItem(SAVED_USER));
      if (saved === NEW_USER) set({ userId: saved });
      else if (Number.isInteger(saved) && saved > 0) set({ userId: saved, users: [saved] });
      call<number[]>("/users?limit=50")
        .then((users) => set({ users }))
        .catch(() => {}); // loadRecs shows the error
      loadRecs();
    },

    setUser: (userId) => {
      localStorage.setItem(SAVED_USER, String(userId));
      rowsRequest++; // drop rows that are still loading for the previous user
      set({ userId, recs: null, recsStatus: "loading", rows: null, pending: [], query: "", message: "" });
      loadRecs();
    },

    search: async (text) => {
      const query = text.trim();
      if (query === get().query) return;
      set({ query, list: [], listStatus: "loading" });
      if (query.length < 2) return;
      try {
        const list = await call<Movie[]>(`/movies?limit=24&q=${encodeURIComponent(query)}`);
        if (get().query === query) set({ list, listStatus: "ready" }); // ignore answers that arrive too late
      } catch {
        if (get().query === query) set({ listStatus: "failed" });
      }
    },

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
