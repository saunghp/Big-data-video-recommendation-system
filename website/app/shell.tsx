"use client";

import Search from "@mui/icons-material/Search";
import Alert from "@mui/material/Alert";
import AppBar from "@mui/material/AppBar";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Container from "@mui/material/Container";
import InputAdornment from "@mui/material/InputAdornment";
import LinearProgress from "@mui/material/LinearProgress";
import Snackbar from "@mui/material/Snackbar";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { likedIds, useStore } from "./store";
import { shortTitle } from "./title";

function MyLikes() {
  const count = useStore((s) => (s.recs ? likedIds(s).size : null)); // unknown while loading
  return (
    <Button
      component={Link}
      href="/likes"
      color="inherit"
      aria-label={count === null ? undefined : `My likes, ${count}`}
      sx={{ whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}
    >
      My likes
      <Box component="span" sx={{ ml: 1, minWidth: "2ch", color: "primary.main" }}>
        {count}
      </Box>
    </Button>
  );
}

function Header() {
  const { search, query } = useStore();
  const [text, setText] = useState("");
  const router = useRouter();
  const showHome = useCallback(() => {
    if (window.location.pathname !== "/") router.push("/");
  }, [router]);

  // Wait until typing pauses before searching. The results are on the home page.
  useEffect(() => {
    if (text.trim() === query) return;
    const timer = setTimeout(() => {
      search(text);
      if (text.trim().length >= 2) showHome();
    }, 300);
    return () => clearTimeout(timer);
  }, [text, query, search, showHome]);

  // Clear the box when the search is closed from somewhere else
  useEffect(
    () => useStore.subscribe((now, before) => {
      if (before.query && !now.query) setText("");
    }),
    [],
  );

  return (
    <AppBar
      position="sticky"
      elevation={0}
      sx={{ bgcolor: "background.default", backgroundImage: "none", borderBottom: 1, borderColor: "divider" }}
    >
      <Container maxWidth="lg">
        <Stack direction="row" sx={{ py: 1.5, gap: 1.5, alignItems: "center", flexWrap: "wrap" }}>
          <Box
            sx={{
              display: "flex", flexGrow: 1, gap: 3, width: { xs: "100%", sm: "auto" }, alignItems: "baseline",
              justifyContent: { xs: "space-between", sm: "flex-start" },
            }}
          >
            <Typography
              component={Link}
              href="/"
              onClick={() => {
                setText("");
                search("");
              }}
              sx={{ fontSize: 20, fontWeight: 700, color: "inherit", textDecoration: "none" }}
            >
              Video recommender
            </Typography>
            <Typography component={Link} href="/results" sx={{ color: "text.secondary", "&:hover": { color: "text.primary" } }}>
              Model results
            </Typography>
          </Box>
          <TextField
            size="small"
            placeholder="Search movies"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && query.length >= 2) showHome();
            }}
            sx={{ width: { sm: 280 }, flexGrow: { xs: 1, sm: 0 }, flexBasis: { xs: 150, sm: "auto" } }}
            slotProps={{
              htmlInput: { "aria-label": "Search movies" },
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
          <MyLikes />
        </Stack>
      </Container>
    </AppBar>
  );
}

export function ApiDown() {
  return (
    <Alert severity="error" variant="outlined">
      {process.env.NODE_ENV === "development" ? (
        <>Can&apos;t reach the API. Start it with <code>uvicorn step4_api:app --reload</code>, then refresh this page.</>
      ) : (
        "The movies can't be loaded right now. Please try again in a minute."
      )}
    </Alert>
  );
}

/** What every page shares: the header, the footer and messages. */
export default function Shell({ footer, children }: { footer: React.ReactNode; children: React.ReactNode }) {
  const start = useStore((s) => s.start);
  // While movies are being found, the home page says so itself
  const updating = useStore((s) => !s.finding && (s.pending.length > 0 || !!s.recs?.refreshing));
  const message = useStore((s) => s.message);
  const clearMessage = useStore((s) => s.clearMessage);
  const undo = useStore((s) => s.undo);
  const clearUndo = useStore((s) => s.clearUndo);
  const setDismissed = useStore((s) => s.setDismissed);
  const like = useStore((s) => s.like);

  useEffect(() => {
    start();
  }, [start]);

  return (
    <>
      <Header />
      {updating && (
        <LinearProgress aria-label="Updating your recommendations" sx={{ position: "fixed", top: 0, left: 0, right: 0, zIndex: 1200 }} />
      )}
      <Container component="main" maxWidth="lg" sx={{ py: { xs: 3, md: 4 }, pb: 10 }}>
        {children}
      </Container>
      {footer}
      <Snackbar open={updating && !undo && !message} message="Updating your recommendations…" />
      {undo && (
        <Snackbar
          key={`${undo.movie.movie_id}-${!!undo.removed}`}
          open
          autoHideDuration={8000}
          onClose={(_, why) => why !== "clickaway" && clearUndo()}
          message={`${shortTitle(undo.movie.title)} ${undo.removed ? "was removed from My likes" : "is hidden"}`}
          action={
            <Button
              size="small"
              color="inherit"
              onClick={() => (undo.removed ? like(undo.movie, undo.removed) : setDismissed(undo.movie, false))}
            >
              Undo
            </Button>
          }
        />
      )}
      <Snackbar open={!!message} autoHideDuration={8000} onClose={(_, why) => why !== "clickaway" && clearMessage()}>
        <Alert severity="error" variant="filled" onClose={clearMessage}>
          {message}
        </Alert>
      </Snackbar>
    </>
  );
}
