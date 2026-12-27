"""
Experiment: can the recommendations be better than those of the current model?

Run step1_baseline.py and step2_als.py first, then:
    python experiment.py           try every model on validation data and pick one winner
    python experiment.py --test    score that winner on the test data, which works only once

Nothing here changes the live model, the database or the website. Results are saved in
output/experiment/.

The data is split by time twice. The test data stays closed until the second command:
    oldest 64% of each user's ratings    fit the models
    next 16%                             validation: compare them
    newest 20%                           test: used once, for the winner

Each result is saved as soon as it is known, so after a crash the first command continues
where it stopped. One model is trained at a time, to save memory.

How the winner is chosen, on validation data only:
    1. Every ALS setting is tried with one random start, on all ratings and on those of
       3.5 or higher. The best 3 of each also get other numbers of iterations.
    2. ALS starts from random numbers, so one run can be lucky. The best 5 of each run
       again with 3 new random starts, and only the average of those counts.
    3. The best ALS on ratings of 3.5 or higher wins, unless the best mix with popularity is
       clearly better: the 95% interval of the NDCG@10 difference is above zero.
    4. Even then, ALS wins if the mix is clearly worse for people with less common tastes:
       that interval is below zero for their NDCG@10 or for their favourite-genre movies.
"""

import argparse
import csv
import json
import os
from collections import Counter
from itertools import product
from pathlib import Path

import numpy as np
from pyspark.ml.recommendation import ALS
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from evaluate import confidence_interval, score, top_lists
from step1_baseline import RELEVANT_RATING, split_by_time

K = 10
GOOD = 3.5  # "only good ratings" keeps ratings this high
# A first run stopped at rank 40 and alpha 0.3. The best settings were at that edge, so rank 80
# and alpha 0.1 were added, before the test data was used
RANKS, REGS = (5, 10, 20, 40, 80), (0.03, 0.1, 0.3, 1.0)
ALPHAS, ITERATIONS = (0.1, 0.3, 1.0, 5.0), (5, 20)
FIRST_SEED, NEW_SEEDS = 42, (1, 2, 3)
NEIGHBOURS, SHRINK = (10, 20, 50, 100, 200), (0, 10, 50)
WEIGHTS = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.7)  # of popularity, in the mix

# A less common taste: the genre has under 10% of all liked movies, and the user likes it
# at least 1.5 times as often as the average user, with 5 or more liked movies
RARE_GENRE, TASTE, MIN_LIKED = 0.10, 1.5, 5


def parse_args():
    p = argparse.ArgumentParser(description="Try to beat the current model")
    p.add_argument("--data", default="data/ml-latest-small", help="unzipped MovieLens folder")
    p.add_argument("--out", default="output", help="folder that steps 1 and 2 saved to")
    p.add_argument("--memory", default="2g", help="Spark driver memory")
    p.add_argument("--test", action="store_true", help="score the winner on the test data")
    return p.parse_args()


class Split:
    """Ratings to learn from, and what each user liked afterwards."""

    def __init__(self, past, future, genres):
        self.past = past.select("userId", "movieId", "rating").cache()
        rows = self.past.orderBy("userId", "movieId").collect()
        users = np.array([r["userId"] for r in rows])
        movies = np.array([r["movieId"] for r in rows])
        ratings = np.array([r["rating"] for r in rows])
        self.users, u = np.unique(users, return_inverse=True)
        self.movies, m = np.unique(movies, return_inverse=True)
        self.ratings = np.zeros((len(self.users), len(self.movies)), dtype=np.float32)
        self.ratings[u, m] = ratings  # 0 means not rated
        self.count = (self.ratings > 0).sum(axis=0)

        self.liked_later = {}
        later = future.filter(F.col("rating") >= RELEVANT_RATING)
        for r in later.orderBy("userId", "movieId").collect():
            self.liked_later.setdefault(r["userId"], set()).add(r["movieId"])
        self.genres = genres
        self.tastes = self.find_tastes()

    def find_tastes(self):
        """The favourite genre of each user with a less common taste, from past likes only."""
        likes = {
            user: [self.movies[i] for i in np.flatnonzero(row >= RELEVANT_RATING)]
            for user, row in zip(self.users, self.ratings)
        }
        everyone = Counter(g for ids in likes.values() for m in ids for g in self.genres[m])
        total = sum(len(ids) for ids in likes.values())
        rare = {g: n / total for g, n in everyone.items() if n / total < RARE_GENRE}
        tastes = {}
        for user in self.liked_later:
            mine = Counter(g for m in likes.get(user, []) for g in self.genres[m] if g in rare)
            lift = {
                g: n / len(likes[user]) / rare[g] for g, n in mine.items() if n >= MIN_LIKED
            }
            if lift and max(lift.values()) >= TASTE:
                tastes[user] = max(sorted(lift), key=lift.get)
        self.own_share = {
            user: np.mean([genre in self.genres[m] for m in likes[user]])
            for user, genre in tastes.items()
        }
        return tastes

    def lists(self, scores):
        """The top 10 of each user. Rated movies are left out, and gaps get popular movies."""
        scores = np.where(np.isfinite(scores), scores, -1e9 + self.count)
        scores = np.where(self.ratings > 0, -np.inf, scores)
        best = np.argsort(-scores, axis=1, kind="stable")[:, :K]
        return {u: [int(m) for m in self.movies[row]] for u, row in zip(self.users, best)}

    def measure(self, scores):
        return self.measure_lists(self.lists(scores))

    def measure_lists(self, lists):
        precision, ndcg = score(lists, self.liked_later, K)
        match = {
            user: sum(genre in self.genres[m] for m in lists[user])
            for user, genre in self.tastes.items()
        }
        rare = np.array([user in self.tastes for user in self.liked_later])
        by_genre = {}
        for genre, n in Counter(self.tastes.values()).most_common():
            fans = [u for u in self.tastes if self.tastes[u] == genre]
            by_genre[genre] = [n, float(np.mean([match[u] for u in fans]))]
        return {
            "ndcg": float(ndcg.mean()),
            "hit_rate": float((precision > 0).mean()),
            "movies": len({m for user in self.liked_later for m in lists[user]}),
            "genre_match": float(np.mean(list(match.values()))),
            "rare_ndcg": float(ndcg[rare].mean()),
            "by_genre": by_genre,
            "users": ndcg,
            "rare_users": ndcg[rare],
            "rare_match": np.array([match[u] for u in self.liked_later if u in match]),
        }


MIX = "Best ALS and popularity mix"
PER_USER = ("users", "rare_users", "rare_match")  # one number for each user


class Saved:
    """Results on disk, one line for each model, written as soon as they are known."""

    def __init__(self, path):
        self.path, self.results = path, {}
        for line in path.read_text().splitlines() if path.exists() else []:
            try:
                key, result = json.loads(line)
            except json.JSONDecodeError:
                continue  # half a line, from a crash
            self.results[key] = {k: np.array(v) if k in PER_USER else v for k, v in result.items()}
        if self.results:
            print(f"Continuing after {len(self.results)} saved results")

    @staticmethod
    def key(setting, seed):
        return json.dumps([setting, seed], sort_keys=True)

    def get(self, setting, seed=None):
        return self.results.get(self.key(setting, seed))

    def add(self, setting, seed, result):
        key = self.key(setting, seed)
        self.results[key] = result
        plain = {k: v.tolist() if k in PER_USER else v for k, v in result.items()}
        with open(self.path, "a") as f:
            f.write("\n" + json.dumps([key, plain]))
            f.flush()
            os.fsync(f.fileno())
        print(f"  {result['ndcg']:.4f}  {name(setting)}, start {seed}", flush=True)
        return result


def popularity(split):
    return np.tile(split.count.astype(np.float64), (len(split.users), 1))


def als(split, setting, seed):
    """Every user's score for every movie. NaN if the model does not know one of them."""
    data = split.past if setting["data"] == "all" else split.past.filter(F.col("rating") >= GOOD)
    model = ALS(
        userCol="userId", itemCol="movieId", ratingCol="rating", implicitPrefs=True, seed=seed,
        rank=setting["rank"], regParam=setting["reg"], alpha=setting["alpha"],
        maxIter=setting["iterations"],
    ).fit(data)  # fmt: skip

    def matrix(factors, ids):
        found = np.full((len(ids), setting["rank"]), np.nan)
        for r in factors.collect():
            found[np.searchsorted(ids, r["id"])] = r["features"]
        return found

    return matrix(model.userFactors, split.users) @ matrix(model.itemFactors, split.movies).T


def item_based(split, setting):
    """Movies that were rated by the same people as the user's own movies."""
    x = (split.ratings >= (GOOD if setting["data"] == "good" else 0.5)).astype(np.float32)
    together = x.T @ x
    count = np.diag(together).copy()
    lengths = np.sqrt(np.outer(count, count))
    # Shrinking lowers the similarity of movies that few people rated together
    similar = np.divide(together, lengths, out=np.zeros_like(together), where=lengths > 0)
    similar *= together / (together + setting["shrink"] + 1e-9)
    np.fill_diagonal(similar, 0)
    limit = np.partition(similar, -setting["neighbours"], axis=1)[:, -setting["neighbours"]]
    similar[similar < limit[:, None]] = 0
    scores = x @ similar.T
    return np.where(scores > 0, scores, np.nan)


def mix(split, scores, weight):
    """ALS and popularity, both scaled to 0-1 over the movies that the user can still get."""

    def scale(values):
        values = np.where(split.ratings > 0, np.nan, values)
        # A user that ALS does not know has only NaN, and gets popular movies
        low = np.nanmin(values, axis=1, keepdims=True, initial=np.inf)
        high = np.nanmax(values, axis=1, keepdims=True, initial=-np.inf)
        return (values - low) / (high - low)

    popular = np.log1p(popularity(split))
    with np.errstate(invalid="ignore"):
        return (1 - weight) * scale(scores) + weight * scale(popular)


def average(results):
    """One result from several random starts."""
    mean = {k: float(np.mean([r[k] for r in results])) for k in results[0]
            if k not in (*PER_USER, "by_genre")}
    mean["by_genre"] = {
        g: [n, float(np.mean([r["by_genre"][g][1] for r in results]))]
        for g, (n, _) in results[0]["by_genre"].items()
    }
    for k in PER_USER:
        mean[k] = np.mean([r[k] for r in results], axis=0)
    mean["spread"] = float(np.std([r["ndcg"] for r in results]))
    return mean


def predict(split, setting, seed):
    kind = setting["model"]
    if kind == "popularity":
        return popularity(split)
    if kind == "item":
        return item_based(split, setting)
    scores = als(split, setting, seed)
    return mix(split, scores, setting["weight"]) if kind == "mix" else scores


def name(s):
    data = "" if s.get("data") != "good" else f", ratings {GOOD}+"
    if s["model"] == "popularity":
        return "Popularity"
    if s["model"] == "item":
        return f"Item-based, {s['neighbours']} neighbours, shrink {s['shrink']}{data}"
    text = f"rank {s['rank']}, reg {s['reg']}, alpha {s['alpha']}, {s['iterations']} it.{data}"
    return f"ALS {text}" if s["model"] == "als" else f"Mix {s['weight']:.0%} popularity + {text}"


def show(title, results):
    print(f"\n=== {title} ===")
    print(f"{'NDCG@10':>8} {'Hit rate':>8} {'Movies':>7} {'Genre':>6}  Model")
    for s, r in results:
        print(f"{r['ndcg']:8.4f} {r['hit_rate']:8.1%} {r['movies']:7.0f} "
              f"{r['genre_match']:6.2f}  {name(s)}")


def best(results, n=None):
    ordered = sorted(results, key=lambda x: -x[1]["ndcg"])
    return ordered[0] if n is None else ordered[:n]


def without_users(result):
    return {k: v for k, v in result.items() if k not in PER_USER}


def difference(new, old, what="users"):
    gain = new[what] - old[what]
    low, high = confidence_interval(gain)
    same = np.isclose(gain, 0)
    return {
        "mean": float(gain.mean()), "low": float(low), "high": float(high),
        "better": int((gain[~same] > 0).sum()), "same": int(same.sum()),
        "worse": int((gain[~same] < 0).sum()),
    }  # fmt: skip


def interval(gain):
    return f"{gain['mean']:+.4f} (95% interval {gain['low']:+.4f} to {gain['high']:+.4f})"


def choose(als_only, mixed):
    """The rule from the top of this file. Returns the winner, and why."""
    checks = {
        "mix_minus_als_ndcg": difference(mixed[1], als_only[1]),
        "rare_tastes_ndcg": difference(mixed[1], als_only[1], "rare_users"),
        "rare_tastes_genre_movies": difference(mixed[1], als_only[1], "rare_match"),
    }
    print("\n=== Mix minus ALS alone (3.5+) ===")
    print(f"NDCG@10, all users:                        {interval(checks['mix_minus_als_ndcg'])}")
    print(f"NDCG@10, less common tastes:               {interval(checks['rare_tastes_ndcg'])}")
    print("Favourite-genre movies, less common tastes: "
          + interval(checks["rare_tastes_genre_movies"]))
    if checks["mix_minus_als_ndcg"]["low"] <= 0:
        return als_only, "The mix is not clearly better than ALS alone", checks
    if checks["rare_tastes_ndcg"]["high"] < 0 or checks["rare_tastes_genre_movies"]["high"] < 0:
        return als_only, "The mix is better on average, but worse for less common tastes", checks
    return mixed, "The mix is clearly better, and not worse for less common tastes", checks


def validate(split, current, saved):
    print(f"\n{len(split.liked_later)} users can be scored. {len(split.tastes)} of them have a "
          f"less common taste: {dict(Counter(split.tastes.values()).most_common())}")

    def run(settings):
        return [
            (s, saved.get(s, FIRST_SEED)
             or saved.add(s, FIRST_SEED, split.measure(als(split, s, FIRST_SEED))))
            for s in settings
        ]

    # 1. All ALS settings, then other numbers of iterations for the best ones
    finalists, tried = [], []
    for data in ("all", "good"):
        grid = [
            {"model": "als", "data": data, "rank": r, "reg": g, "alpha": a, "iterations": 10}
            for r, g, a in product(RANKS, REGS, ALPHAS)
        ]
        results = run(grid)
        results += run([{**s, "iterations": i} for s, _ in best(results, 3) for i in ITERATIONS])
        show(f"ALS on {data} ratings: best 8 of {len(results)}, one random start",
             best(results, 8))
        tried += results
        finalists += [s for s, _ in best(results, 5)]
    if current not in finalists:
        finalists.append(current)

    # 2. New random starts for the best ones, alone and mixed with popularity
    def rerun(setting):
        mixes = [{**setting, "model": "mix", "weight": w} for w in WEIGHTS]
        for seed in NEW_SEEDS:
            missing = [s for s in (setting, *mixes) if not saved.get(s, seed)]
            scores = als(split, setting, seed) if missing else None
            for s in missing:
                own = scores if s is setting else mix(split, scores, s["weight"])
                saved.add(s, seed, split.measure(own))
        return [
            (s, average([saved.get(s, seed) for seed in NEW_SEEDS])) for s in (setting, *mixes)
        ]

    again = [rerun(s) for s in finalists]
    als_results = [results[0] for results in again]
    mixes = [m for results in again for m in results[1:]]
    show("ALS finalists, average of 3 new random starts", best(als_results, len(als_results)))
    show(f"Mix of ALS and popularity: best 8 of {len(mixes)}", best(mixes, 8))

    items = []
    for data, n, shrink in product(("all", "good"), NEIGHBOURS, SHRINK):
        s = {"model": "item", "data": data, "neighbours": n, "shrink": shrink}
        items.append((s, saved.get(s) or saved.add(s, None, split.measure(item_based(split, s)))))
    show(f"Item-based: best 5 of {len(items)}", best(items, 5))

    # 3. The best of each kind
    popular = ({"model": "popularity"}, split.measure(popularity(split)))
    now = next(x for x in als_results if x[0] == current)
    kinds = {
        "Popularity baseline": popular,
        "Current model": now,
        "Best ALS, all ratings": best([x for x in als_results if x[0]["data"] == "all"]),
        "Best ALS, ratings 3.5+": best([x for x in als_results if x[0]["data"] == "good"]),
        "Best item-based": best(items),
        MIX: best(mixes),
    }
    show("Best of each kind", list(kinds.values()))
    print("\nMovies of their favourite genre in the top 10, for users with a less common taste")
    print(f"(such movies are {10 * np.mean(list(split.own_share.values())):.1f} of every 10 "
          "that they liked before)")
    genres = list(now[1]["by_genre"])
    print(f"{'':28}{'All':>6}" + "".join(f"{g[:11]:>12}" for g in genres))
    print(f"{'Users':28}{len(split.tastes):>6}"
          + "".join(f"{now[1]['by_genre'][g][0]:>12}" for g in genres))
    for kind, (_, r) in kinds.items():
        print(f"{kind:28}{r['genre_match']:6.2f}"
              + "".join(f"{r['by_genre'][g][1]:12.2f}" for g in genres))

    winner, reason, checks = choose(kinds["Best ALS, ratings 3.5+"], kinds[MIX])
    gain = difference(winner[1], now[1])
    print(f"\nChosen: {name(winner[0])}\nWhy: {reason}")
    print(f"NDCG@10 against the current model: {interval(gain)}")
    return {
        "winner": winner[0],
        "reason": reason,
        "checks": checks,
        "gain": gain,
        "als_settings_tried": len(tried),
        "tastes": dict(Counter(split.tastes.values())),
        "best": {k: {"setting": s, **without_users(r)} for k, (s, r) in kinds.items()},
        "all": [{"setting": s, **without_users(r)}
                for s, r in [*tried, *als_results, *mixes, *items]],
    }


def test(split, winner, current_lists):
    # The current model is not trained again. These are the lists that step 2 saved
    now = split.measure_lists(current_lists)
    new = split.measure(predict(split, winner, FIRST_SEED))
    gain = difference(new, now)
    print(f"\n=== Test data, {len(split.liked_later)} users ===")
    print(f"{'':16}{'NDCG@10':>9}{'Hit rate':>10}{'Movies':>8}{'Genre':>7}{'NDCG, rare tastes':>19}")
    for label, r in (("Current model", now), ("Winner", new)):
        print(f"{label:16}{r['ndcg']:9.4f}{r['hit_rate']:10.1%}{r['movies']:8.0f}"
              f"{r['genre_match']:7.2f}{r['rare_ndcg']:19.4f}")
    print(f"\nWinner: {name(winner)}")
    print(f"NDCG@10 against the current model: {interval(gain)}")
    print(f"Better for {gain['better']} users, worse for {gain['worse']}, "
          f"the same for {gain['same']}")
    rare = {k: difference(new, now, k) for k in ("rare_users", "rare_match")}
    print(f"Less common tastes, NDCG@10:        {interval(rare['rare_users'])}")
    print(f"Less common tastes, genre movies:   {interval(rare['rare_match'])}")
    return {
        "winner": winner, "gain": gain, "rare_tastes": rare,
        "current": without_users(now), "new": without_users(new),
    }  # fmt: skip


def main():
    args = parse_args()
    out = Path(args.out)
    folder = out / "experiment"
    chosen, tested = folder / "validation.json", folder / "test.json"
    if not (out / "als_metrics.json").exists():
        raise SystemExit("Run step1_baseline.py and step2_als.py first.")
    if args.test and not chosen.exists():
        raise SystemExit("Run this without --test first, to choose a winner.")
    if tested.exists():
        raise SystemExit(f"The test data was already used. See {tested}.")
    folder.mkdir(exist_ok=True)

    with open(Path(args.data) / "movies.csv", encoding="utf-8", newline="") as f:
        genres = {
            # IMAX is a screen format, not a genre
            int(r["movieId"]): set(r["genres"].split("|")) - {"IMAX", "(no genres listed)"}
            for r in csv.DictReader(f)
        }
    saved = json.loads((out / "als_metrics.json").read_text())
    params = saved["implicit_params"]
    current = {"model": "als", "data": "all", "rank": params["rank"], "reg": params["regParam"],
               "alpha": params["alpha"], "iterations": 10}

    spark = (
        SparkSession.builder.appName("Experiment")
        .master("local[8]")
        .config("spark.driver.memory", args.memory)
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    train = spark.read.parquet(str(out / "train"))

    if args.test:
        split = Split(train, spark.read.parquet(str(out / "test")), genres)
        users = spark.createDataFrame([(int(u),) for u in split.liked_later], "userId INT")
        lists = top_lists(spark.read.parquet(str(out / "recommendations")), users, K)
        _, ndcg = score(lists, split.liked_later, K)
        if abs(ndcg.mean() - saved["ndcg_at_k"]) > 0.0001:
            raise SystemExit("The saved lists don't match als_metrics.json. Run step 2 again.")
        result = test(split, json.loads(chosen.read_text())["winner"], lists)
        tested.write_text(json.dumps(result, indent=2) + "\n")
    else:
        result = validate(
            Split(*split_by_time(train), genres), current, Saved(folder / "models.jsonl")
        )
        chosen.write_text(json.dumps(result, indent=2) + "\n")
    print(f"\nSaved to {tested if args.test else chosen}")
    spark.stop()


if __name__ == "__main__":
    main()
