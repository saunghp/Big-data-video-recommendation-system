import Box from "@mui/material/Box";
import Link from "@mui/material/Link";
import Typography from "@mui/material/Typography";
import type { Metadata } from "next";
import BackButton from "../back-button";
import published from "./results.json"; // written by evaluate.py --publish
import DatasetSwitch from "./switch";

export const metadata: Metadata = {
  title: "Model results",
  description: "How the recommendations compare with simply showing popular movies",
};

// One meaning each on the whole page. Every pair was checked for colour blindness, and each
// colour for contrast with the page background.
const ALS = "#e07a55";
const BASELINE = "#5a9bd6";
const SAME = "#6f6166";

type Pair = { baseline: number; als: number };
type Results = (typeof published.datasets)[number];

const count = (n: number) => n.toLocaleString("en");
const score = (n: number) => n.toFixed(4);

function change({ baseline, als }: Pair) {
  if (als >= baseline * 2) return `${(als / baseline).toFixed(1)} times as many`;
  const by = Math.round((als / baseline - 1) * 100);
  return by === 0 ? "about the same" : `${Math.abs(by)}% ${by > 0 ? "higher" : "lower"}`;
}

/** Two bars that start at zero. Every value is also written as text. */
function Bars({ pair, format }: { pair: Pair; format: (n: number) => string }) {
  const max = Math.max(pair.baseline, pair.als);
  const rows = [
    { name: "ALS", value: pair.als, colour: ALS },
    { name: "Baseline", value: pair.baseline, colour: BASELINE },
  ];
  return (
    <Box component="dl" sx={{ m: 0, display: "grid", gridTemplateColumns: "auto minmax(0, 1fr) auto", columnGap: 1.5, rowGap: 1, alignItems: "center" }}>
      {rows.map(({ name, value, colour }) => (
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
    pair: results.ndcg,
    format: score,
  },
  {
    name: "Share of picks that were hits",
    term: `Precision@${results.k}`,
    text: `The share of the ${results.k} recommended movies that were hits. Higher is better.`,
    pair: results.precision,
    format: score,
  },
  {
    name: "Variety of movies",
    term: "Aggregate diversity",
    text: "Different movies across all lists. Higher means more variety, so not everyone sees the same few movies.",
    pair: results.movies_recommended,
    format: count,
  },
  {
    name: "Error in predicted ratings",
    term: "RMSE",
    text: "The typical error when predicting a star rating. Lower is better.",
    pair: results.rmse,
    format: score,
  },
];

const groupsOf = (split: Results["users_by_ndcg"]) => [
  { name: "ALS was better", value: split.better, colour: ALS },
  { name: "No difference", value: split.same, colour: SAME },
  { name: "Baseline was better", value: split.worse, colour: BASELINE },
];

const tested = (results: Results) => [
  `Each user's oldest 80% of ratings were used for training, and the newest 20% for testing: ${count(results.train_ratings)} and ${count(results.test_ratings)} ratings.`,
  "Settings were chosen on a part of the training data. The test data was only used at the end.",
  `A hit is a recommended movie that the user rated 4 stars or higher in the test period. ${count(results.users_scored)} users had at least one such movie, so they are the ones scored.`,
  "The baseline recommends the most rated movies that a user has not rated yet. For RMSE, it predicts each movie's average rating.",
];

const limits = (results: Results) => [
  results.size.ratings < 1_000_000
    ? "This is a small dataset, tested offline and not with real visitors."
    : "This was tested offline, not with real visitors.",
  "The website's own model learns from all ratings, so it is not exactly the model scored here.",
  "RMSE comes from a second ALS model that predicts star ratings. The website does not use it.",
  "The live updates after a like have not been evaluated.",
  "The split follows each user's own timeline, so both methods can learn from other people's later ratings.",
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

export default function ResultsPage() {
  const options = published.datasets.map((results) => ({
    name: results.name,
    content: <DatasetResults results={results} />,
  }));
  return (
    <>
      <BackButton />
      {options.length > 1 ? <DatasetSwitch options={options} /> : options[0].content}
    </>
  );
}

function DatasetResults({ results }: { results: Results }) {
  const { k, size, users_scored: users, users_with_hit: hits, ndcg_gain: gain } = results;
  const groups = groupsOf(results.users_by_ndcg);
  const same = results.users_by_ndcg.same;
  const noHit = results.users_without_hit;
  const percent = (n: number) => `${Math.round((n / users) * 100)}%`;
  const certain = gain.low > 0;
  return (
    <>
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "minmax(0, 1fr)", md: "3fr 2fr" }, gap: { xs: 4, md: 8 }, alignItems: "end", pt: { md: 3 } }}>
        <Box>
          <Typography variant="h1" sx={{ fontSize: "clamp(2.1rem, 4.6vw, 3.5rem)", lineHeight: 1.08 }}>
            {percent(hits.als)} of users got a movie they went on to like
          </Typography>
          <Typography sx={{ mt: 2.5, fontSize: 18, maxWidth: "52ch" }}>
            That is with {k} recommendations each from ALS, the method behind this website. Showing the most popular
            movies instead reached {percent(hits.baseline)}.
          </Typography>
        </Box>
        <Box>
          <Typography component="h2" sx={{ mb: 1.5, fontWeight: 600 }}>
            <ChartTitle name="Users with at least one hit" term={`Hit rate@${k}`} />
          </Typography>
          <Bars pair={hits} format={percent} />
        </Box>
      </Box>

      <Heading>ALS compared with the baseline</Heading>
      <Typography color="text.secondary" sx={{ mb: 4 }}>
        Each chart has its own scale and starts at zero.
      </Typography>
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "minmax(0, 1fr)", md: "repeat(2, minmax(0, 1fr))" }, columnGap: 8, rowGap: 5 }}>
        {measures(results).map(({ name, term, text, pair, format }) => (
          <Box component="section" key={name} sx={{ display: "flex", flexDirection: "column" }}>
            <Box sx={{ display: "flex", gap: 2, justifyContent: "space-between", alignItems: "baseline" }}>
              <Typography variant="h3" sx={{ fontSize: 20, fontWeight: 650 }}><ChartTitle name={name} term={term} /></Typography>
              <Typography variant="body2" sx={{ fontWeight: 600, whiteSpace: "nowrap" }}>{change(pair)}</Typography>
            </Box>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, mb: 2, flexGrow: 1 }}>{text}</Typography>
            <Bars pair={pair} format={format} />
          </Box>
        ))}
      </Box>

      <Heading>It is not better for everyone</Heading>
      <Typography sx={{ mb: 3, maxWidth: "70ch" }}>
        This compares how good both lists are (NDCG@{k}) for each of the {count(users)} users. For {count(same)} of
        them there is no difference: {count(noHit)} had no hit in either list, and {count(same - noHit)} had hits in both
        lists and the same score.
      </Typography>
      <Box aria-hidden sx={{ display: "flex", gap: "2px", height: 28 }}>
        {groups.map(({ name, value, colour }) => (
          <Box
            key={name}
            sx={{ flex: `${value} 1 0`, bgcolor: colour, "&:first-of-type": { borderRadius: "4px 0 0 4px" }, "&:last-of-type": { borderRadius: "0 4px 4px 0" } }}
          />
        ))}
      </Box>
      <Box component="ul" sx={{ listStyle: "none", m: 0, mt: 2, p: 0, display: "flex", flexWrap: "wrap", columnGap: 4, rowGap: 1 }}>
        {groups.map(({ name, value, colour }) => (
          <Box component="li" key={name} sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            <Box aria-hidden sx={{ width: 12, height: 12, borderRadius: "3px", bgcolor: colour }} />
            <Typography variant="body2">
              {name}: <strong>{count(value)}</strong> ({percent(value)})
            </Typography>
          </Box>
        ))}
      </Box>
      <Typography sx={{ mt: 3, maxWidth: "70ch" }}>
        On average, ALS adds {score(gain.mean)} to NDCG@{k}. The 95% confidence interval is {score(gain.low)} to{" "}
        {score(gain.high)}.{" "}
        {certain
          ? "It stays above zero, so the improvement is unlikely to be luck."
          : "It includes zero, so the difference could be luck."}
      </Typography>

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
