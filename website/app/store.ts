import { create } from "zustand";

export type Movie = {
  movie_id: number;
  title: string;
  year: number | null;
  genres: string[];
  tmdb_id: number | null;
  because?: string | null;
};
type Recommendations = {
  guest: boolean; // false until the first like or dismissal is saved
  source: "live" | "als" | "popular" | "top_rated";
  movies: Movie[];
  liked: number[];
  dismissed: number[];
  last_event: number; // the time of the newest change that Spark has finished
  refreshing: boolean; // Spark is still working on the list
};
export type Row = { id: string; title: string; movies: Movie[] };
export type LikedMovie = Movie & { liked_at: number };

/** A like, or a removed like, that is not in the recommendations yet. */
type Change = {
  movie: Movie;
  liked: boolean;
  likedAt: number | null; // for the order on "My likes", and to put a removed like back in its place
  ts?: number; // when the API sent it to Spark
  failed?: boolean;
};
type UndoOffer = { movie: Movie; removed?: Change }; // removed: a like. Otherwise a dismissal
type Status = "loading" | "ready" | "failed";

type State = {
  recs: Recommendations | null;
  recsStatus: Status;
  rows: Row[] | null; // null while loading
  pending: Change[]; // the last change of each movie, until Spark has finished it
  likes: LikedMovie[] | null; // for "My likes". Null until they have loaded
  likesFailed: boolean;
  dismissed: number[]; // "Not interested", including what is still being saved
  undo: UndoOffer | null;
  message: string;

  query: string;
  list: Movie[]; // search results
  listStatus: Status;

  start: () => void;
  search: (query: string) => Promise<void>;
  like: (movie: Movie, removed?: Change) => Promise<void>;
  unlike: (movie: Movie) => Promise<void>;
  loadLikes: () => Promise<void>;
  setDismissed: (movie: Movie, dismissed: boolean) => Promise<void>;
  clearUndo: () => void;
  deleteData: () => Promise<void>;
  clearMessage: () => void;
};

// The browser adds the guest's cookie by itself. Code on this page can't read it.
async function call<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch("/backend" + path, options);
  if (!res.ok) throw new Error(`API returned ${res.status}`);
  return res.status === 204 ? (undefined as T) : res.json();
}

const FAST_MS = 250; // how often to look for an update, for the first 5 seconds
const SLOW_MS = 1000; // after that
const GIVE_UP_MS = 30_000;
let polling = false;
let waitingSince = 0; // the newest change
let rowsRequest = 0;
let recsRequest = 0;
let likesRequest = 0;
let saving: Promise<unknown> = Promise.resolve();
const changing = new Map<number, { dismissed: boolean }>(); // dismissals that are not saved yet

/**
 * Changes are saved one at a time, in order. The first one creates the guest, so the
 * next must wait for the cookie, or it would create a second guest.
 */
function save<T>(path: string, options: () => RequestInit) {
  const saved = saving.then(() => call<T>(path, options()));
  saving = saved.catch(() => {});
  return saved;
}

const without = (ids: number[], id: number) => ids.filter((other) => other !== id);

/** What the guest likes, including clicks that Spark has not finished yet. */
export function likedIds({ recs, pending }: Pick<State, "recs" | "pending">) {
  const ids = new Set(recs?.liked);
  for (const { movie, liked } of pending) {
    if (liked) ids.add(movie.movie_id);
    else ids.delete(movie.movie_id);
  }
  return ids;
}

export const useStore = create<State>((set, get) => {
  // Keeps the old rows if this fails. The top picks work without them.
  async function loadRows() {
    const request = ++rowsRequest;
    const rows = await call<Row[]>("/me/rows").catch(() => get().rows ?? []);
    if (request === rowsRequest) set({ rows }); // ignore answers that arrive too late
  }

  async function loadRecs() {
    const request = ++recsRequest;
    try {
      const recs = await call<Recommendations>("/me/recommendations");
      if (request !== recsRequest) return; // a newer request has taken over
      const ids = (r: Recommendations | null) => r && `${r.movies.map((m) => m.movie_id)}|${r.liked}|${r.dismissed}`;
      const changed = ids(recs) !== ids(get().recs);
      set((s) => ({
        recs,
        recsStatus: "ready",
        pending: s.pending.filter(({ ts }) => !ts || ts > recs.last_event),
        dismissed: [
          ...recs.dismissed.filter((id) => !changing.has(id)),
          ...[...changing].filter(([, change]) => change.dismissed).map(([id]) => id),
        ],
      }));
      if (changed) loadRows();
      if (recs.refreshing) waitForUpdate();
    } catch {
      if (request === recsRequest) set({ recsStatus: "failed" });
    }
  }

  // Spark needs a moment, so keep checking until it has finished the changes or the new list
  async function waitForUpdate() {
    if (polling) return;
    polling = true;
    waitingSince = Date.now();
    const waited = () => Date.now() - waitingSince;
    const waiting = () => get().pending.length > 0 || get().recs?.refreshing;
    while (waiting() && waited() < GIVE_UP_MS) {
      await new Promise((done) => setTimeout(done, waited() < 5000 ? FAST_MS : SLOW_MS));
      await loadRecs();
    }
    polling = false;
    set((s) => ({ recs: s.recs && { ...s.recs, refreshing: false } }));
    if (get().pending.length > 0) {
      set({
        pending: [],
        message: "The update is taking too long. Check that step5_stream.py is running.",
      });
    }
  }

  /** Shows the change at once, sends it to Spark, and takes it back if it can't be sent. */
  async function changeLike(change: Change, path: string, options: () => RequestInit) {
    const id = change.movie.movie_id;
    const others = () => get().pending.filter((other) => other.movie.movie_id !== id);
    const current = () => get().pending.includes(change); // false after another click on this movie
    const before = get().pending.find((other) => other.movie.movie_id === id);
    set({ pending: [...others(), change] });
    try {
      const sent = await save<{ ts: number; liked_at: number | null }>(path, options);
      const known = !change.liked && before?.liked && !before.failed ? before.likedAt : null;
      Object.assign(change, { ts: sent.ts, likedAt: known ?? sent.liked_at });
      waitingSince = Date.now(); // check quickly again, also if an earlier change is still waiting
      waitForUpdate();
      return true;
    } catch {
      change.failed = true;
      if (current()) set({ pending: before && !before.failed ? [...others(), before] : others() });
      waitForUpdate();
      return false;
    }
  }

  return {
    recs: null,
    recsStatus: "loading",
    rows: null,
    pending: [],
    likes: null,
    likesFailed: false,
    dismissed: [],
    undo: null,
    message: "",
    query: "",
    list: [],
    listStatus: "ready",

    start: () => {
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

    like: async (movie, removed) => {
      const id = movie.movie_id;
      const wasDismissed = get().dismissed.includes(id);
      const shown = { dismissed: false }; // the API cancels "Not interested" when it gets a like
      if (wasDismissed) changing.set(id, shown);
      set((s) => ({ dismissed: without(s.dismissed, id), undo: null, message: "" }));
      const sent = await changeLike(
        { movie, liked: true, likedAt: removed ? removed.likedAt : Date.now() },
        "/me/likes",
        () => ({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          // By now the removal has been answered, so its old time is known
          body: JSON.stringify({ movie_id: id, liked_at: removed?.likedAt }),
        }),
      );
      if (changing.get(id) === shown) changing.delete(id);
      if (sent) return;
      set((s) => ({
        dismissed: wasDismissed ? [...s.dismissed, id] : s.dismissed,
        message: "The like wasn't sent. Check that the API and Kafka are running.",
      }));
    },

    unlike: async (movie) => {
      const removed: Change = { movie, liked: false, likedAt: null };
      set({ undo: { movie, removed }, message: "" });
      if (await changeLike(removed, `/me/likes/${movie.movie_id}`, () => ({ method: "DELETE" }))) return;
      set((s) => ({
        undo: s.undo?.removed === removed ? null : s.undo,
        message: "The like wasn't removed. Check that the API and Kafka are running.",
      }));
    },

    loadLikes: async () => {
      const request = ++likesRequest;
      try {
        const likes = await call<LikedMovie[]>("/me/likes");
        if (request === likesRequest) set({ likes, likesFailed: false });
      } catch {
        if (request === likesRequest) set({ likesFailed: true });
      }
    },

    // The change shows at once, and is taken back if it can't be saved
    setDismissed: async (movie, dismissed) => {
      const id = movie.movie_id;
      const change = { dismissed };
      const show = (value: boolean) =>
        set((s) => ({ dismissed: value ? [...without(s.dismissed, id), id] : without(s.dismissed, id) }));

      changing.set(id, change);
      show(dismissed);
      set({ undo: dismissed ? { movie } : null, message: "" });
      const saved = await save(`/me/dismissed/${id}`, () => ({ method: dismissed ? "PUT" : "DELETE" })).then(
        () => true,
        () => false,
      );

      if (changing.get(id) !== change) return; // changed again
      changing.delete(id);
      if (saved) return loadRecs();
      show(!dismissed);
      set({ undo: null, message: "Your choice wasn't saved. Check that the API is running." });
    },

    clearUndo: () => set({ undo: null }),

    deleteData: async () => {
      const before = get().pending;
      try {
        await save("/me", () => ({ method: "DELETE" }));
        set((s) => ({ undo: null, message: "", likes: null, pending: s.pending.filter((change) => !before.includes(change)) }));
        await loadRecs();
      } catch {
        set({ message: "Your data wasn't deleted. Check that the API and Redis are running." });
      }
    },

    clearMessage: () => set({ message: "" }),
  };
});
