import Box from "@mui/material/Box";
import Typography from "@mui/material/Typography";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { cache, Suspense } from "react";
import { API } from "../../api";
import BackButton from "../../back-button";
import MovieRow, { LoadingRow } from "../../row";
import type { Movie } from "../../store";

type Props = { params: Promise<{ name: string }> };
type Profile = {
  name: string;
  ratings: number;
  favourites: Movie[];
  recommended: Movie[];
  profiles: { key: string; name: string }[];
};

/** The profile from our API, which only knows a few names. Null if there is no such profile. */
const getProfile = cache(async (name: string): Promise<Profile | null> => {
  if (!/^[a-z]{1,20}$/.test(name)) return null;
  const res = await fetch(`${API}/demo/${name}`, { signal: AbortSignal.timeout(8000) });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`API returned ${res.status}`);
  return res.json();
});

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const profile = await getProfile((await params).name).catch(() => undefined);
  if (profile === undefined) return {}; // the API is down, and the page says so
  if (!profile) return { title: "Demo profile not found" };
  return {
    title: `Demo profile: ${profile.name}`,
    description: "What a MovieLens user liked, and what the model recommends to them",
  };
}

export default function DemoPage({ params }: Props) {
  return (
    <>
      <BackButton />
      <Suspense fallback={<><LoadingRow /><LoadingRow /></>}>
        <DemoView params={params} />
      </Suspense>
    </>
  );
}

async function DemoView({ params }: Props) {
  const { name: key } = await params;
  const profile = await getProfile(key);
  if (!profile) notFound();
  return (
    <>
      <Typography variant="h2" component="h1">
        Demo profile: {profile.name}
      </Typography>
      <Typography color="text.secondary" sx={{ mt: 1.5, maxWidth: "62ch", lineHeight: 1.6 }}>
        A real but anonymous MovieLens user who rated {profile.ratings} movies. Compare what they liked with what the
        model recommends. This page is view only.
      </Typography>
      <Box
        component="nav"
        aria-label="Demo profiles"
        sx={{
          mt: 2.5, display: "flex", flexWrap: "wrap", gap: 1,
          "& a": {
            display: "flex", alignItems: "center", minHeight: 44, px: 2, border: 1, borderColor: "divider", borderRadius: 1,
            color: "text.primary", textDecoration: "none",
          },
          "& a:hover": { borderColor: "text.primary" },
          "& a:focus-visible": { outline: "3px solid", outlineColor: "primary.main", outlineOffset: 3 },
          "& a[aria-current]": { borderColor: "primary.main", color: "primary.main", fontWeight: 650 },
        }}
      >
        {profile.profiles.map((other) => (
          // Replaces this page, so that Back leaves the demo
          <Link key={other.key} href={`/demo/${other.key}`} replace aria-current={other.key === key ? "page" : undefined}>
            {other.name}
          </Link>
        ))}
      </Box>
      <MovieRow title="Some of their favourites" movies={profile.favourites} viewOnly />
      <MovieRow title="Recommended for them" movies={profile.recommended} viewOnly />
    </>
  );
}
