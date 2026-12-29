import Box from "@mui/material/Box";
import Link from "@mui/material/Link";
import Typography from "@mui/material/Typography";
import type { Metadata } from "next";
import { Suspense } from "react";
import BackButton from "../back-button";
import published from "./results.json"; // written by evaluate.py and run_32m.py, with --publish
import DatasetSwitch from "./switch";

export const metadata: Metadata = {
  title: "Model results",
  description: "How the new ALS model compares with simply showing popular movies, on two MovieLens datasets",
};

// One meaning each on the whole page. Every pair was checked for colour blindness, and each
// colour for contrast with the page background.
const NEW = "#e07a55";
const OLD = "#e3c878";
const POPULARITY = "#5a9bd6";
const SAME = "#6f6166";

type Scores = { precision: number; ndcg: number; users_with_hit: number; movies_recommended: number };
type Against = { gain: number; low: number; high: number; better: number; same: number; worse: number; no_hit: number };
type Taste = { genre: string; users: number; popularity: number; old?: number; new: number };

/** Only the small dataset has the old model and RMSE, and only 32M has the optional facts. */
type Results = {
  name: string;
  size: { ratings: number; users: number; movies: number; movies_listed: number };
  k: number;
  train_ratings: number;
  test_ratings: number;
  users_scored: number;
  users_without_high_rating?: number;
  /** The dataset that the settings were chosen on, if it is another one. */
  settings_from?: string;
  run?: { seconds: number; peak_memory_mb: number; ratings_learned: number };
  rmse?: { averages: number; als: number };
  models: { new: Scores; old?: Scores; popularity: Scores };
  new_against: { old?: Against; popularity: Against };
  tastes: Taste[];
};

/** The largest first, because the first one opens when the link has no ?data=. */
const DATASETS: Results[] = [...published.datasets].sort((a, b) => b.size.ratings - a.size.ratings);

const LINKS: Record<string, { link: string; name: string }> = {
  "ml-32m": { link: "32m", name: "32M" },
  "ml-latest-small": { link: "small", name: "Small" },
};
const linkOf = ({ name }: Results) => LINKS[name] ?? { link: name, name };

const LAPTOP_MEMORY = "16 GB"; // the only number about the run that isn't in results.json

type Bar = { name: string; value: number; colour: string };

const MODELS = [
  { key: "new", name: "New ALS", colour: NEW },
  { key: "old", name: "Old ALS", colour: OLD },
  { key: "popularity", name: "Popularity", colour: POPULARITY },
] as const;

/** The models that were tested on this dataset. */
const modelsOf = (results: Results) => MODELS.filter(({ key }) => results.models[key]);

/** One bar for each model. */
function barsOf(results: Results, measure: keyof Scores): Bar[] {
  return modelsOf(results).map(({ key, name, colour }) => ({ name, colour, value: results.models[key]![measure] }));
}

const count = (n: number) => n.toLocaleString("en");
const millions = (n: number) => `${(n / 1e6).toFixed(1)} million`;
const score = (n: number) => n.toFixed(4);
const percentOf = (n: number, results: Results) => `${Math.round((n / results.users_scored) * 100)}%`;

/** The first bar compared with the second. */
function change([now, before]: Bar[]) {
  const by = Math.round((now.value / before.value - 1) * 100);
  return by === 0 ? "about the same" : `${Math.abs(by)}% ${by > 0 ? "higher" : "lower"} than ${before.name}`;
}

/** Bars that start at zero. Every value is also written as text. */
function Bars({ bars, format }: { bars: Bar[]; format: (n: number) => string }) {
  const max = Math.max(...bars.map(({ value }) => value));
  return (
    <Box component="dl" sx={{ m: 0, display: "grid", gridTemplateColumns: "auto minmax(0, 1fr) auto", columnGap: 1.5, rowGap: 1, alignItems: "center" }}>
      {bars.map(({ name, value, colour }) => (
        <Box key={name} sx={{ display: "contents" }}>
          <Typography component="dt" variant="body2">{name}</Typography>
          <Box aria-hidden sx={{ height: 16, width: `${(value / max) * 100}%`, bgcolor: colour, borderRadius: "0 4px 4px 0" }} />
          <Typography component="dd" variant="body2" sx={{ m: 0, textAlign: "right", fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>
            {format(value)}
          </Typography>
        </Box>
      ))}
    </Box>
  );
}

const measures = (results: Results) => [
  {
    name: "Good picks near the top",
    term: `NDCG@${results.k}`,
    text: "Rewards hits near the top of the list. Higher is better.",
    bars: barsOf(results, "ndcg"),
    format: score,
  },
  {
    name: "Share of picks that were hits",
    term: `Precision@${results.k}`,
    text: `The share of the ${results.k} recommended movies that were hits. Higher is better.`,
    bars: barsOf(results, "precision"),
    format: score,
  },
  {
    name: "Variety of movies",
    term: "Aggregate diversity",
    text: "Different movies across all lists. Higher means more variety, so not everyone sees the same few movies.",
    bars: barsOf(results, "movies_recommended"),
    format: count,
  },
  ...(results.rmse ? [{
    name: "Error in predicted ratings",
    term: "RMSE",
    text: "A separate test. Another ALS model predicts star ratings, and the website does not use it. Lower is better.",
    bars: [
      { name: "Rating ALS", value: results.rmse.als, colour: SAME },
      { name: "Movie averages", value: results.rmse.averages, colour: SAME },
    ],
    format: score,
  }] : []),
];

const tested = (results: Results) => [
  `Each user's oldest 80% of ratings were used for training, and the newest 20% for testing: ${count(results.train_ratings)} and ${count(results.test_ratings)} ratings.`,
  results.settings_from
    ? `Settings were chosen on the small dataset (${results.settings_from}), not tuned for ${linkOf(results).name}.`
    : "Settings were chosen on a part of the training data. The test data was only used at the end.",
  `A hit is a recommended movie that the user rated 4 stars or higher in the test period. ${count(results.users_scored)} users had at least one such movie, so they are the ones scored.`,
  results.models.old
    ? "The new ALS learns only from ratings of 3.5 or higher. The old ALS learned from all ratings, so a movie that somebody disliked also counted as one they chose."
    : "The new ALS learns only from ratings of 3.5 or higher, so a movie that somebody disliked does not count as one they chose.",
  "Popularity recommends the most rated movies that a user has not rated yet.",
  ...(results.users_without_high_rating
    ? [`${count(results.users_without_high_rating)} of the scored users had no training rating of 3.5 or higher. They got popular movies from both methods, and they count in the scores.`]
    : []),
];

const limits = (results: Results) => [
  results.size.ratings < 1_000_000
    ? "This is a small dataset, tested offline and not with real visitors."
    : "This was tested offline, not with real visitors.",
  `Even with the new model, ${percentOf(results.users_scored - results.models.new.users_with_hit, results)} of users got no movie that they went on to like.`,
  ...results.tastes
    .filter((taste) => taste.new < 0.1)
    .map((taste) => `The new model recommended ${taste.new === 0 ? "no" : "almost no"} ${taste.genre} movies ${taste.new === 0 ? "at all " : ""}to the ${count(taste.users)} users who like them most.`),
  ...(results.settings_from
    ? [
        "Settings chosen on this dataset might give a better score.",
        "Website guests get a mix of ALS and movies similar to their likes. That mix was not tested on this dataset.",
      ]
    : [
        "The website's own model also learns from the newest 20% of ratings, so it is not exactly the model scored here.",
        "Website guests get a mix of ALS and movies similar to their likes. That mix was only checked on a part of the training data, not on the test data.",
      ]),
  "The split follows each user's own timeline, so all methods can learn from other people's later ratings.",
];

/** A plain name, with the technical one beside it in smaller text. */
function ChartTitle({ name, term }: { name: string; term: string }) {
  return (
    <>
      {name}{" "}
      <Box component="span" sx={{ ml: 0.5, fontSize: 14, fontWeight: 400, color: "text.secondary", whiteSpace: "nowrap" }}>
        {term}
      </Box>
    </>
  );
}

function Heading({ children }: { children: React.ReactNode }) {
  return <Typography variant="h2" sx={{ mt: 8, mb: 1 }}>{children}</Typography>;
}

function List({ items }: { items: string[] }) {
  return (
    <Box component="ul" sx={{ m: 0, pl: 2.5, maxWidth: "70ch", listStyle: "disc", "& li + li": { mt: 1 } }}>
      {items.map((item) => (
        <Typography component="li" key={item}>{item}</Typography>
      ))}
    </Box>
  );
}

export default function ResultsPage({ searchParams }: PageProps<"/results">) {
  return (
    <>
      <BackButton />
      <Suspense fallback={<Box sx={{ minHeight: "100vh" }} />}>
        <SelectedResults searchParams={searchParams} />
      </Suspense>
    </>
  );
}

/** The dataset in the link, such as /results?data=small. */
async function SelectedResults({ searchParams }: Pick<PageProps<"/results">, "searchParams">) {
  const { data } = await searchParams;
  const results = DATASETS.find((dataset) => linkOf(dataset).link === data) ?? DATASETS[0];
  const options = DATASETS.map((dataset) => ({ ...linkOf(dataset), detail: `${count(dataset.size.ratings)} ratings` }));
  return (
    <>
      {options.length > 1 && <DatasetSwitch options={options} selected={linkOf(results).link} />}
      <DatasetResults results={results} />
    </>
  );
}

/** How long the test took, and what it needed. */
function Run({ run }: { run: NonNullable<Results["run"]> }) {
  const facts = [
    { name: "Run time", value: `${Math.floor(run.seconds / 60)}m ${run.seconds % 60}s` },
    { name: "Peak memory", value: `${(run.peak_memory_mb / 1024).toFixed(1)} GB` },
    { name: "Laptop memory", value: LAPTOP_MEMORY },
  ];
  return (
    <>
      <Heading>Run on one laptop</Heading>
      <Typography sx={{ maxWidth: "70ch" }}>
        This covers the whole test, from reading the ratings to the scores. ALS learned from the{" "}
        {millions(run.ratings_learned)} training ratings of 3.5 or higher.
      </Typography>
      <Box component="dl" sx={{ m: 0, mt: 3, display: "flex", flexWrap: "wrap", columnGap: 6, rowGap: 2 }}>
        {facts.map(({ name, value }) => (
          <Box key={name}>
            <Typography component="dt" variant="body2" color="text.secondary">{name}</Typography>
            <Typography component="dd" sx={{ m: 0, fontSize: 24, fontWeight: 650 }}>{value}</Typography>
          </Box>
        ))}
      </Box>
    </>
  );
}

/** For how many users the new model was better or worse than another one. */
function Comparison({ results, other }: { results: Results; other: "old" | "popularity" }) {
  const against = results.new_against[other];
  if (!against) return null;
  const { gain, low, high, better, same, worse, no_hit: noHit } = against;
  const { name, colour } = MODELS.find(({ key }) => key === other)!;
  const groups = [
    { name: "New ALS was better", value: better, colour: NEW },
    { name: "No difference", value: same, colour: SAME },
    { name: `${name} was better`, value: worse, colour },
  ];
  return (
    <Box component="section" sx={{ mt: 4 }}>
      <Typography variant="h3" sx={{ mb: 1.5, fontSize: 20, fontWeight: 650 }}>New ALS against {name}</Typography>
      <Box aria-hidden sx={{ display: "flex", gap: "2px", height: 28 }}>
        {groups.map((group) => (
          <Box
            key={group.name}
            sx={{ flex: `${group.value} 1 0`, bgcolor: group.colour, "&:first-of-type": { borderRadius: "4px 0 0 4px" }, "&:last-of-type": { borderRadius: "0 4px 4px 0" } }}
          />
        ))}
      </Box>
      <Box component="ul" sx={{ listStyle: "none", m: 0, mt: 2, p: 0, display: "flex", flexWrap: "wrap", columnGap: 4, rowGap: 1 }}>
        {groups.map((group) => (
          <Box component="li" key={group.name} sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            <Box aria-hidden sx={{ width: 12, height: 12, borderRadius: "3px", bgcolor: group.colour }} />
            <Typography variant="body2">
              {group.name}: <strong>{count(group.value)}</strong> ({percentOf(group.value, results)})
            </Typography>
          </Box>
        ))}
      </Box>
      <Typography sx={{ mt: 2, maxWidth: "70ch" }}>
        Of the {count(same)} without a difference, {count(noHit)} had no hit in either list. On average, the new ALS adds{" "}
        {score(gain)} to NDCG@{results.k}. The 95% confidence interval is {score(low)} to {score(high)}.{" "}
        {low > 0
          ? "It stays above zero, so the improvement is unlikely to be luck."
          : "It includes zero, so the difference could be luck."}
      </Typography>
    </Box>
  );
}

/** How many movies of their favourite genre people with less common tastes get. */
function Tastes({ results }: { results: Results }) {
  const models = modelsOf(results).toReversed();
  const number = { textAlign: "right", fontVariantNumeric: "tabular-nums" } as const;
  return (
    <Box
      component="table"
      sx={{
        width: "100%", maxWidth: 640, borderCollapse: "collapse", fontSize: { xs: 14, sm: 16 },
        "& th, & td": { py: 1, pr: { xs: 1, sm: 2 }, borderBottom: 1, borderColor: "divider", textAlign: "left", fontWeight: 400 },
        "& thead th": { fontWeight: 600, verticalAlign: "bottom" }, "& tr > :last-child": { pr: 0 },
      }}
    >
      <thead>
        <tr>
          <th scope="col">Favourite genre</th>
          <Box component="th" scope="col" sx={{ "&&": number }}>Users</Box>
          {models.map(({ key, name }) => (
            <Box component="th" scope="col" key={key} sx={{ "&&": number }}>{name}</Box>
          ))}
        </tr>
      </thead>
      <tbody>
        {results.tastes.map((taste) => (
          <tr key={taste.genre}>
            <th scope="row">{taste.genre}</th>
            <Box component="td" sx={{ "&&": number }}>{count(taste.users)}</Box>
            {models.map(({ key }) => (
              <Box component="td" key={key} sx={{ "&&": { ...number, fontWeight: key === "new" ? 650 : 400 } }}>
                {taste[key]!.toFixed(1)}
              </Box>
            ))}
          </tr>
        ))}
      </tbody>
    </Box>
  );
}

function DatasetResults({ results }: { results: Results }) {
  const { k, size } = results;
  const { popularity, old, new: now } = results.models;
  const hits = (model: Scores) => percentOf(model.users_with_hit, results);
  const charts = measures(results);
  return (
    <>
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "minmax(0, 1fr)", md: "3fr 2fr" }, gap: { xs: 4, md: 8 }, alignItems: "end", pt: { md: 3 } }}>
        <Box>
          <Typography variant="h1" sx={{ fontSize: "clamp(2.1rem, 4.6vw, 3.5rem)", lineHeight: 1.08 }}>
            {hits(now)} of users got a movie they went on to like
          </Typography>
          {results.settings_from && (
            <Typography sx={{ mt: 2.5, fontSize: 18, fontWeight: 600, maxWidth: "52ch" }}>
              This tests the same method on more data. The website&apos;s own model is trained on the small dataset.
            </Typography>
          )}
          <Typography sx={{ mt: results.settings_from ? 1.5 : 2.5, fontSize: 18, maxWidth: "52ch" }}>
            {results.settings_from ? `The ${hits(now)} is` : "That is"} with {k} recommendations each from the new ALS model, the method behind this website.{" "}
            {old
              ? `The old model reached ${hits(old)}, and simply showing the most popular movies ${hits(popularity)}.`
              : `Simply showing the most popular movies reached ${hits(popularity)}.`}
          </Typography>
        </Box>
        <Box>
          <Typography component="h2" sx={{ mb: 1.5, fontWeight: 600 }}>
            <ChartTitle name="Users with at least one hit" term={`Hit rate@${k}`} />
          </Typography>
          <Bars bars={barsOf(results, "users_with_hit")} format={(n) => percentOf(n, results)} />
        </Box>
      </Box>

      {results.run && <Run run={results.run} />}

      <Heading>The models compared</Heading>
      <Typography color="text.secondary" sx={{ mb: 4 }}>
        Each chart has its own scale and starts at zero.
      </Typography>
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "minmax(0, 1fr)", md: `repeat(${charts.length === 3 ? 3 : 2}, minmax(0, 1fr))` }, columnGap: charts.length === 3 ? 5 : 8, rowGap: 5 }}>
        {charts.map(({ name, term, text, bars, format }) => (
          <Box component="section" key={name} sx={{ display: "flex", flexDirection: "column" }}>
            <Typography variant="h3" sx={{ fontSize: 20, fontWeight: 650 }}><ChartTitle name={name} term={term} /></Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, flexGrow: 1 }}>{text}</Typography>
            <Typography variant="body2" sx={{ mt: 1, mb: 1.5, fontWeight: 600 }}>{bars[0].name}: {change(bars)}</Typography>
            <Bars bars={bars} format={format} />
          </Box>
        ))}
      </Box>

      <Heading>It is not better for everyone</Heading>
      <Typography sx={{ maxWidth: "70ch" }}>
        This compares how good the lists are (NDCG@{k}) for each of the {count(results.users_scored)} users.
      </Typography>
      <Comparison results={results} other="old" />
      <Comparison results={results} other="popularity" />

      <Heading>Less common tastes</Heading>
      <Typography sx={{ mb: 2.5, maxWidth: "70ch" }}>
        Some users like a genre much more than most people do. This is how many of their {k} recommended movies are from
        that genre, on average.
        {results.tastes.every(({ users }) => users < 100) && " The groups are small, so differences between the models can be luck."}
      </Typography>
      <Tastes results={results} />

      <Heading>How it was tested</Heading>
      <Typography sx={{ mb: 2, maxWidth: "70ch" }}>
        The data is <Link href="https://grouplens.org/datasets/movielens/">MovieLens</Link> ({results.name}): {count(size.ratings)} ratings
        from {count(size.users)} users. It lists {count(size.movies_listed)} movies, and {count(size.movies)} of them have
        at least one rating.
      </Typography>
      <List items={tested(results)} />

      <Heading>Limits</Heading>
      <Box sx={{ mt: 2 }}>
        <List items={limits(results)} />
      </Box>
    </>
  );
}
