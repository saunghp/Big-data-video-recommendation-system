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
  dismissed: number[];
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
  dismissed: number[]; // "Not interested", including what is still being saved
  undo: Movie | null; // just dismissed, so Undo is offered
  message: string;

  query: string;
  list: Movie[]; // search results
  listStatus: Status;

  start: () => void;
  setUser: (userId: number) => void;
  search: (query: string) => Promise<void>;
  like: (movie: Movie) => Promise<void>;
  setDismissed: (movie: Movie, dismissed: boolean) => Promise<void>;
  clearUndo: () => void;
  resetChoices: () => Promise<void>;
  clearMessage: () => void;
};

async function call<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(API + path, options);
  if (!res.ok) throw new Error(`API returned ${res.status}`);
  return res.status === 204 ? (undefined as T) : res.json();
}

let polling = false;
let rowsRequest = 0;
let recsRequest = 0;
let saving: Promise<unknown> = Promise.resolve(); // dismissals are saved one at a time, in order
const changing = new Map<number, { dismissed: boolean }>(); // dismissals that are not saved yet

const without = (ids: number[], id: number) => ids.filter((other) => other !== id);

export const useStore = create<State>((set, get) => {
  // Keeps the old rows if this fails. The top picks work without them.
  async function loadRows() {
    const request = ++rowsRequest;
    const rows = await call<Row[]>(`/users/${get().userId}/rows`).catch(() => get().rows ?? []);
    if (request === rowsRequest) set({ rows }); // ignore answers that arrive too late
  }

  async function loadRecs() {
    const request = ++recsRequest;
    try {
      const recs = await call<Recommendations>(`/users/${get().userId}/recommendations`);
      if (request !== recsRequest) return; // a newer request or another user has taken over
      const ids = (r: Recommendations | null) => r && `${r.movies.map((m) => m.movie_id)}|${r.liked}|${r.dismissed}`;
      const changed = ids(recs) !== ids(get().recs);
      set((s) => ({
        recs,
        recsStatus: "ready",
        pending: s.pending.filter((id) => !recs.liked.includes(id)),
        dismissed: [
          ...recs.dismissed.filter((id) => !changing.has(id)),
          ...[...changing].filter(([, change]) => change.dismissed).map(([id]) => id),
        ],
      }));
      if (changed) loadRows();
    } catch {
      if (request === recsRequest) set({ recsStatus: "failed" });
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
    dismissed: [],
    undo: null,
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
      changing.clear();
      set({
        userId, recs: null, recsStatus: "loading", rows: null, pending: [], dismissed: [], undo: null, query: "", message: "",
      });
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
      const id = movie.movie_id;
      const wasDismissed = get().dismissed.includes(id);
      const change = { dismissed: false }; // the API cancels "Not interested" when it gets a like
      if (wasDismissed) changing.set(id, change);
      set((s) => ({ pending: [...s.pending, id], dismissed: without(s.dismissed, id), undo: null, message: "" }));
      try {
        await call("/likes", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ user_id: userId, movie_id: id }),
        });
        if (changing.get(id) === change) changing.delete(id);
        if (get().userId === userId) waitForUpdate();
      } catch {
        if (get().userId !== userId) return;
        if (changing.get(id) === change) changing.delete(id);
        set((s) => ({
          pending: without(s.pending, id),
          dismissed: wasDismissed ? [...s.dismissed, id] : s.dismissed,
          message: "The like wasn't sent. Check that the API and Kafka are running.",
        }));
      }
    },

    // The change shows at once, and is taken back if it can't be saved
    setDismissed: async (movie, dismissed) => {
      const { userId } = get();
      const id = movie.movie_id;
      const change = { dismissed };
      const show = (value: boolean) =>
        set((s) => ({ dismissed: value ? [...without(s.dismissed, id), id] : without(s.dismissed, id) }));

      changing.set(id, change);
      show(dismissed);
      set({ undo: dismissed ? movie : null, message: "" });
      const save = saving.then(() =>
        call(`/users/${userId}/dismissed/${id}`, { method: dismissed ? "PUT" : "DELETE" }),
      );
      saving = save.catch(() => {});
      const saved = await save.then(() => true, () => false);

      if (changing.get(id) !== change) return; // changed again, or the user was switched
      changing.delete(id);
      if (saved) return loadRecs();
      show(!dismissed);
      set({ undo: null, message: "Your choice wasn't saved. Check that the API is running." });
    },

    clearUndo: () => set({ undo: null }),

    resetChoices: async () => {
      try {
        await saving;
        await call(`/users/${get().userId}/choices`, { method: "DELETE" });
        set({ undo: null });
        await loadRecs();
      } catch {
        set({ message: "Your choices weren't reset. Check that the API and Redis are running." });
      }
    },

    clearMessage: () => set({ message: "" }),
  };
});
