"use client";

import Check from "@mui/icons-material/Check";
import Search from "@mui/icons-material/Search";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import ButtonBase from "@mui/material/ButtonBase";
import InputAdornment from "@mui/material/InputAdornment";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import { useEffect, useId, useRef, useState } from "react";
import { SHADE, TEXT_SHADOW } from "../card";
import DemoLink from "../demo/link";
import Poster from "../poster";
import { LoadingRow } from "../row";
import { ApiDown } from "../shell";
import { useStore, type Movie } from "../store";
import { shortTitle } from "../title";

const ENOUGH = 3; // picks before the recommendations can be made
const FOCUS = { outline: "3px solid", outlineColor: "primary.main", outlineOffset: 3 };

type Mood = { key: string; name: string };
type Starters = { matching: Movie[]; varied: Movie[] };

/** Loads from the API: undefined while loading, null if it failed. No path means nothing to load. */
function useApi<T>(path: string | null) {
  const [loaded, setLoaded] = useState<{ path: string; data: T | null }>();
  useEffect(() => {
    if (!path) return;
    let current = true;
    fetch("/backend" + path)
      .then((res) => (res.ok ? res.json() : null))
      .catch(() => null)
      .then((data) => current && setLoaded({ path, data }));
    return () => {
      current = false;
    };
  }, [path]);
  return loaded?.path === path ? loaded?.data : undefined;
}

/** The title of a step. Moving the focus here tells screen readers about the new step. */
function StepTitle({ children, focus }: { children: string; focus: boolean }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (!focus) return;
    heading.current?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, [focus]);
  return (
    <Typography ref={heading} tabIndex={-1} variant="h2" component="h1" sx={{ outline: "none" }}>
      {children}
    </Typography>
  );
}

function MoodStep({ moods, mood, onChoose }: { moods: Mood[]; mood?: string | null; onChoose: (mood: string | null) => void }) {
  return (
    <Box
      component="ul"
      sx={{
        display: "grid", gridTemplateColumns: { xs: "1fr 1fr", md: "1fr 1fr 1fr" }, gap: { xs: 1.5, sm: 2 },
        m: 0, mt: 3, p: 0, listStyle: "none",
      }}
    >
      {[...moods, { key: null, name: "Any mood" }].map(({ key, name }) => (
        <Box component="li" key={name} sx={key ? {} : { gridColumn: "1 / -1" }}>
          <ButtonBase
            onClick={() => onChoose(key)}
            sx={{
              width: "100%", minHeight: key ? { xs: 76, sm: 96 } : 56, px: 2, borderRadius: 1, border: 1,
              borderColor: mood === key ? "primary.main" : "divider", bgcolor: key ? "background.paper" : "transparent",
              fontFamily: "inherit", fontSize: { xs: 17, sm: 20 }, fontWeight: key ? 650 : 400, lineHeight: 1.25,
              "&:hover": { borderColor: "text.primary" }, "&.Mui-focusVisible": FOCUS,
            }}
          >
            {name}
          </ButtonBase>
        </Box>
      ))}
    </Box>
  );
}

function Tile({ movie, picked, onToggle }: { movie: Movie; picked: boolean; onToggle: () => void }) {
  return (
    <ButtonBase
      aria-pressed={picked}
      onClick={onToggle}
      sx={{
        position: "relative", display: "flex", width: "100%", aspectRatio: "16 / 10", overflow: "hidden", borderRadius: 1,
        alignItems: "flex-end", justifyContent: "flex-start", textAlign: "left", "&.Mui-focusVisible": FOCUS,
      }}
    >
      <Poster movie={movie} sizes="(max-width: 600px) 50vw, (max-width: 900px) 33vw, 280px" />
      <Box sx={{ position: "absolute", inset: 0, background: SHADE }} />
      {picked && (
        <>
          <Box sx={{ position: "absolute", inset: 0, border: "3px solid", borderColor: "primary.main", borderRadius: 1 }} />
          <Check
            sx={{ position: "absolute", top: 8, right: 8, p: 0.5, fontSize: 28, borderRadius: "50%", bgcolor: "primary.main", color: "primary.contrastText" }}
          />
        </>
      )}
      <Box component="span" sx={{ position: "relative", m: 1.5, textShadow: TEXT_SHADOW }}>
        <Typography
          component="span"
          sx={{
            fontSize: { xs: 15, sm: 17 }, fontWeight: 650, lineHeight: 1.2, overflowWrap: "anywhere",
            display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden",
          }}
        >
          {shortTitle(movie.title)}
        </Typography>
        {movie.year && (
          <Typography component="span" variant="body2">
            {movie.year}
          </Typography>
        )}
      </Box>
    </ButtonBase>
  );
}

type TilesProps = { title: string; movies: Movie[]; picks: Movie[]; onToggle: (movie: Movie) => void };

function Tiles({ title, movies, picks, onToggle }: TilesProps) {
  const headingId = useId();
  if (movies.length === 0) return null;
  return (
    <Box component="section" aria-labelledby={headingId} sx={{ mt: 4 }}>
      <Typography id={headingId} variant="h3" component="h2" sx={{ mb: 1.5, fontSize: 20, fontWeight: 650, overflowWrap: "anywhere" }}>
        {title}
      </Typography>
      <Box
        component="ul"
        sx={{
          display: "grid", gridTemplateColumns: { xs: "1fr 1fr", sm: "1fr 1fr 1fr", md: "1fr 1fr 1fr 1fr" },
          gap: { xs: 1.5, sm: 2 }, m: 0, p: 0, listStyle: "none",
        }}
      >
        {movies.map((movie) => (
          <Box component="li" key={movie.movie_id} sx={{ minWidth: 0 }}>
            <Tile movie={movie} picked={picks.some((p) => p.movie_id === movie.movie_id)} onToggle={() => onToggle(movie)} />
          </Box>
        ))}
      </Box>
    </Box>
  );
}

type Props = {
  first?: boolean; // a new visitor, who can skip this
  likes?: Movie[]; // already picked, newest first
  onDone?: () => void;
};

/** Choose a mood, and then at least 3 movies. Nothing is saved before "Show my movies". */
export default function Chooser({ first = false, likes = [], onDone }: Props) {
  const choose = useStore((s) => s.choose);
  const skip = useStore((s) => s.skip);
  const dismissed = useStore((s) => s.dismissed);
  const savedMood = useStore((s) => s.mood);
  const [mood, setMood] = useState<string | null | undefined>(savedMood ?? undefined); // null: any mood
  const [step, setStep] = useState<"mood" | "pick">("mood");
  const [moved, setMoved] = useState(false); // the focus only moves after a click
  const [picks, setPicks] = useState(likes); // the newest pick is last, after the old likes
  const [yours, setYours] = useState(likes); // shown first: old likes and movies found by searching
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [saving, setSaving] = useState(false);

  const moods = useApi<Mood[]>("/moods");
  const starters = useApi<Starters>(step === "pick" ? `/starters${mood ? `?mood=${mood}` : ""}` : null);
  const results = useApi<Movie[]>(query.length >= 2 ? `/movies?limit=12&q=${encodeURIComponent(query)}` : null);

  // Wait until typing pauses before searching
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 300);
    return () => clearTimeout(timer);
  }, [text]);

  if (moods === null || starters === null) return <ApiDown />;
  if (!moods) return <LoadingRow />;

  function go(next: "mood" | "pick") {
    setStep(next);
    setMoved(true);
  }

  const isIn = (list: Movie[], movie: Movie) => list.some((other) => other.movie_id === movie.movie_id);
  const shown = (list: Movie[]) =>
    list.filter((movie) => !isIn(yours, movie) && !dismissed.includes(movie.movie_id));

  function toggle(movie: Movie) {
    setPicks((old) => (isIn(old, movie) ? old.filter((p) => p.movie_id !== movie.movie_id) : [...old, movie]));
  }

  function toggleFound(movie: Movie) {
    if (!isIn(yours, movie)) setYours((old) => [...old, movie]);
    toggle(movie);
  }

  async function finish() {
    setSaving(true);
    const sent = await choose(mood ?? null, picks, likes.filter((movie) => !isIn(picks, movie)));
    setSaving(false);
    if (sent) onDone?.();
  }

  if (step === "mood") {
    return (
      <Box sx={{ maxWidth: 820, mx: "auto", py: { md: 3 } }}>
        <Stack direction="row" sx={{ gap: 2, alignItems: "center", justifyContent: "space-between" }}>
          <StepTitle key="mood" focus={moved}>What are you in the mood for?</StepTitle>
          {first && (
            <Button color="inherit" sx={{ flexShrink: 0 }} onClick={() => skip(null)}>
              Skip
            </Button>
          )}
        </Stack>
        <MoodStep
          moods={moods}
          mood={mood}
          onChoose={(chosen) => {
            setMood(chosen);
            go("pick");
          }}
        />
        {first && <DemoLink />}
      </Box>
    );
  }

  const missing = ENOUGH - picks.length;
  return (
    <>
      <StepTitle key="pick" focus={moved}>Pick at least 3 movies you like</StepTitle>
      <Typography color="text.secondary" sx={{ mt: 1, mb: 2.5, lineHeight: 1.6 }}>
        Your recommendations will follow these movies.
      </Typography>
      <TextField
        size="small"
        placeholder="Find another movie"
        value={text}
        onChange={(e) => setText(e.target.value)}
        sx={{ width: "100%", maxWidth: 420 }}
        slotProps={{
          htmlInput: { "aria-label": "Find another movie", maxLength: 200 },
          input: {
            type: "search",
            startAdornment: (
              <InputAdornment position="start">
                <Search fontSize="small" />
              </InputAdornment>
            ),
          },
        }}
      />
      {query.length >= 2 ? (
        results === undefined ? (
          <LoadingRow />
        ) : results === null ? (
          <Box sx={{ mt: 4 }}><ApiDown /></Box>
        ) : results.length === 0 ? (
          <Alert severity="info" variant="outlined" sx={{ mt: 4 }}>
            No movies match that title. Try a shorter word.
          </Alert>
        ) : (
          <Tiles title={`Results for “${query}”`} movies={results} picks={picks} onToggle={toggleFound} />
        )
      ) : (
        <>
          <Tiles title="Your picks" movies={yours} picks={picks} onToggle={toggle} />
          {starters ? (
            <>
              <Tiles
                title={moods.find(({ key }) => key === mood)?.name ?? ""}
                movies={shown(starters.matching)}
                picks={picks}
                onToggle={toggle}
              />
              <Tiles
                title={mood ? "Something different" : "Well-known movies"}
                movies={shown(starters.varied)}
                picks={picks}
                onToggle={toggle}
              />
            </>
          ) : (
            <LoadingRow />
          )}
        </>
      )}
      <Stack
        direction="row"
        sx={{
          position: "sticky", bottom: 0, zIndex: 2, mt: 4, py: 1.5, gap: 1, flexWrap: "wrap", alignItems: "center",
          bgcolor: "background.default", borderTop: 1, borderColor: "divider",
        }}
      >
        <Typography role="status" sx={{ flexGrow: 1, fontVariantNumeric: "tabular-nums" }}>
          {picks.length} picked{missing > 0 && `, ${missing} more to go`}
        </Typography>
        <Button color="inherit" disabled={saving} onClick={() => go("mood")}>
          Change mood
        </Button>
        {first && (
          <Button color="inherit" disabled={saving} onClick={() => skip(mood ?? null)}>
            Skip
          </Button>
        )}
        <Button variant="contained" disabled={missing > 0} loading={saving} onClick={finish} sx={{ width: { xs: "100%", sm: "auto" } }}>
          Show my movies
        </Button>
      </Stack>
    </>
  );
}
