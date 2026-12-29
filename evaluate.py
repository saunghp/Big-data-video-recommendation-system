"""
Compare popularity, the old ALS and the new ALS, user by user, for the results page.

Run step1_baseline.py and step2_als.py first, then:
    python evaluate.py              save the numbers to output/evaluation.json
    python evaluate.py --publish    also update the website's results page

It uses the files that steps 1 and 2 saved, so nothing is trained again. Spark does the work on
the ratings, and Python only gets a few numbers per user, so large datasets fit in memory.
run_32m.py uses the same functions.
--publish changes website/app/results/results.json. Commit that file, so the
page works without Spark or the API. It has totals only, no MovieLens data.
It can hold several datasets. Publishing one leaves the others as they were.
"""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

from step1_baseline import RELEVANT_RATING, load, movie_stats, recommend_popular

SAMPLES = 10_000  # for the confidence interval
MODELS = ("popularity", "old", "new")
# A less common taste: the genre has under 10% of all liked movies, and the user likes it
# at least 1.5 times as often as the average user, with 5 or more liked movies
RARE_GENRE, TASTE, MIN_LIKED = 0.10, 1.5, 5
PUBLISHED = Path(__file__).resolve().parent / "website/app/results/results.json"


def parse_args():
    p = argparse.ArgumentParser(description="Compare ALS with the baseline")
    p.add_argument("--out", default="output", help="folder that steps 1 and 2 saved to")
    p.add_argument("--publish", action="store_true", help="also update the website's results page")
    p.add_argument("--pool", type=int, default=500, help="the --pool used in step 1")
    p.add_argument("--memory", default="2g", help="Spark driver memory")
    return p.parse_args()


# top_lists, score and find_tastes keep every list in Python. That is fine for the small
# dataset, and experiment.py uses them. Below them are the versions for any size.


def top_lists(recs, users, k):
    """Each user's recommended movies, best first."""
    rows = recs.join(users, "userId").filter(F.col("rank") <= k)
    lists = defaultdict(list)
    for r in rows.orderBy("userId", "rank").select("userId", "movieId").collect():
        lists[r["userId"]].append(r["movieId"])
    return lists


def score(lists, relevant, k):
    """Precision and NDCG for every user, in the same order as `relevant`."""
    discount = 1 / np.log2(np.arange(2, k + 2))
    precision, ndcg = [], []
    for user, liked in relevant.items():
        hits = np.zeros(k)
        for i, movie in enumerate(lists.get(user, [])):
            hits[i] = movie in liked
        precision.append(hits.sum() / k)
        ndcg.append((hits * discount).sum() / discount[: len(liked)].sum())
    return np.array(precision), np.array(ndcg)


def load_genres(data):
    """The genres of each movie. IMAX is left out, because it is a screen format."""
    with open(Path(data) / "movies.csv", encoding="utf-8", newline="") as f:
        return {
            int(r["movieId"]): set(r["genres"].split("|")) - {"IMAX", "(no genres listed)"}
            for r in csv.DictReader(f)
        }


def find_tastes(likes, genres, users):
    """
    The favourite genre of each of these users with a less common taste. `likes` has the
    movies that every user liked in the training data.
    """
    everyone = Counter(g for movies in likes.values() for m in movies for g in genres[m])
    total = sum(len(movies) for movies in likes.values())
    rare = {g: n / total for g, n in everyone.items() if n / total < RARE_GENRE}
    tastes = {}
    for user in users:
        mine = Counter(g for m in likes.get(user, []) for g in genres[m] if g in rare)
        lift = {g: n / len(likes[user]) / rare[g] for g, n in mine.items() if n >= MIN_LIKED}
        if lift and max(lift.values()) >= TASTE:
            tastes[user] = max(sorted(lift), key=lift.get)
    return tastes


def score_users(recs, relevant, k):
    """
    Precision and NDCG for every user in `relevant`, in order of user id. The same as score(),
    but Spark does the counting. `recs` and `relevant` are Spark tables.
    """
    hits = (
        recs.filter(F.col("rank") <= k)
        .join(relevant, ["userId", "movieId"])
        .groupBy("userId")
        .agg(F.count("*").alias("hits"), F.sum(1 / F.log2(F.col("rank") + 1)).alias("dcg"))
    )
    rows = (
        relevant.groupBy("userId").agg(F.count("*").alias("liked"))
        .join(hits, "userId", "left").fillna(0, ["hits", "dcg"])
        .orderBy("userId").select("liked", "hits", "dcg").collect()
    )
    liked, hits, dcg = np.array(rows, dtype=float).T
    # The best possible DCG when a user has 1, 2, ... k liked movies
    ideal = np.cumsum(1 / np.log2(np.arange(2, k + 2)))
    return hits / k, dcg / ideal[np.minimum(liked, k).astype(int) - 1]


def movie_genres(spark, genres):
    """load_genres() as a Spark table with one row for each movie and genre."""
    rows = [(movie, genre) for movie, names in genres.items() for genre in sorted(names)]
    return F.broadcast(spark.createDataFrame(rows, "movieId INT, genre STRING"))


def user_tastes(train, by_genre, users):
    """The same as find_tastes(), as a Spark table with userId and genre."""
    likes = train.filter(F.col("rating") >= RELEVANT_RATING).select("userId", "movieId")
    total = likes.count()
    everyone = likes.join(by_genre, "movieId").groupBy("genre").count().collect()
    rare = [(r["genre"], r["count"] / total) for r in everyone if r["count"] / total < RARE_GENRE]
    rare = F.broadcast(likes.sparkSession.createDataFrame(rare, "genre STRING, share DOUBLE"))
    best = Window.partitionBy("userId").orderBy(F.desc("lift"), "genre")
    likes = likes.join(users, "userId")
    return (
        likes.join(by_genre, "movieId").join(rare, "genre")
        .groupBy("userId", "genre", "share").agg(F.count("*").alias("n"))
        .filter(F.col("n") >= MIN_LIKED)
        .join(likes.groupBy("userId").agg(F.count("*").alias("liked")), "userId")
        .withColumn("lift", F.col("n") / F.col("liked") / F.col("share"))
        .filter(F.col("lift") >= TASTE)
        .withColumn("place", F.row_number().over(best))
        .filter("place = 1").select("userId", "genre")
    )


def genre_movies(recs, tastes, by_genre):
    """For each taste: how many recommended movies in total have that favourite genre."""
    rows = recs.join(tastes, "userId").join(by_genre, ["movieId", "genre"])
    return {r["genre"]: r["count"] for r in rows.groupBy("genre").count().collect()}


def check(name, ours, saved):
    """The numbers here must agree with the ones that steps 1 and 2 reported."""
    if abs(ours - saved) > 0.0001:
        raise SystemExit(
            f"{name} is {ours:.4f} here, but steps 1 and 2 saved {saved:.4f}. "
            "Run step1_baseline.py and step2_als.py again. Nothing was written."
        )


def confidence_interval(gain):
    """95% bootstrap interval: how the average gain varies if we redraw the users."""
    rng = np.random.default_rng(42)
    means = [rng.choice(gain, len(gain)).mean() for _ in range(SAMPLES)]
    return np.percentile(means, [2.5, 97.5])


def compare(precision, ndcg, new, old):
    """How much better `new` is than `old`, over the same users."""
    gain = ndcg[new] - ndcg[old]
    same = np.isclose(gain, 0)
    low, high = confidence_interval(gain)
    return {
        "gain": round(float(gain.mean()), 4),
        "low": round(float(low), 4),
        "high": round(float(high), 4),
        "better": int(((gain > 0) & ~same).sum()),
        "same": int(same.sum()),
        "worse": int(((gain < 0) & ~same).sum()),
        # All of these are also in "same", because both of their scores are 0
        "no_hit": int(((precision[new] == 0) & (precision[old] == 0)).sum()),
    }


def publish(results):
    """Add this dataset to the website's file, or replace its earlier results."""
    datasets = json.loads(PUBLISHED.read_text())["datasets"] if PUBLISHED.exists() else []
    datasets = [d for d in datasets if d["name"] != results["name"]] + [results]
    datasets.sort(key=lambda d: (d["size"]["ratings"], d["name"]))
    # Replace the file in one step, so a crash can't leave it half written
    temporary = PUBLISHED.with_suffix(".tmp")
    temporary.write_text(json.dumps({"datasets": datasets}, indent=2) + "\n")
    temporary.replace(PUBLISHED)


def main():
    args = parse_args()
    out = Path(args.out)
    files = [out / "baseline_metrics.json", out / "als_metrics.json"]
    if not all(f.exists() for f in files):
        raise SystemExit("Run step1_baseline.py and step2_als.py first.")
    baseline, als = (json.loads(f.read_text()) for f in files)
    if "implicit" not in als:
        raise SystemExit("These results are from an older version. Run step2_als.py again.")
    if (baseline["data"], baseline["k"]) != (als["data"], als["k"]):
        raise SystemExit("Steps 1 and 2 used different --data or --k. Run them again.")
    k = baseline["k"]

    spark = (
        SparkSession.builder.appName("Evaluate")
        .master("local[*]")
        .config("spark.driver.memory", args.memory)
        .config("spark.sql.shuffle.partitions", "16")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    train = spark.read.parquet(str(out / "train")).cache()
    test = spark.read.parquet(str(out / "test"))
    relevant = test.filter(F.col("rating") >= RELEVANT_RATING).select("userId", "movieId").cache()
    users = relevant.select("userId").distinct()
    stats, _ = movie_stats(train)

    recs = {"popularity": recommend_popular(train, users, stats, k, args.pool)}
    for name in ("old", "new"):
        recs[name] = spark.read.parquet(str(out / f"recommendations_{name}"))
    by_genre = movie_genres(spark, load_genres(baseline["data"]))
    tastes = user_tastes(train, by_genre, users).cache()
    fans = {r["genre"]: r["count"] for r in tastes.groupBy("genre").count().collect()}

    precision, ndcg, movies, in_genre = {}, {}, {}, {}
    for name in MODELS:
        top = recs[name].filter(F.col("rank") <= k).join(users, "userId").cache()
        precision[name], ndcg[name] = score_users(top, relevant, k)
        movies[name] = top.select("movieId").distinct().count()
        in_genre[name] = genre_movies(top, tastes, by_genre)
        top.unpersist()
        saved = baseline if name == "popularity" else als["implicit"][name]
        check(f"{name} precision", precision[name].mean(), saved["precision_at_k"])
        check(f"{name} NDCG", ndcg[name].mean(), saved["ndcg_at_k"])

    size = (
        train.unionByName(test)
        .agg(
            F.count("*").alias("ratings"),
            F.countDistinct("userId").alias("users"),
            F.countDistinct("movieId").alias("movies"),
        )
        .first().asDict()
    )
    _, listed = load(spark, Path(baseline["data"]))
    size["movies_listed"] = listed.count()  # some movies have no ratings
    spark.stop()

    results = {
        "name": Path(baseline["data"]).name,
        "size": size,
        "k": k,
        "train_ratings": baseline["train_ratings"],
        "test_ratings": baseline["test_ratings"],
        "users_scored": len(ndcg["new"]),
        # Predicting ratings is another task, with its own ALS model
        "rmse": {"averages": baseline["rmse"], "als": als["rmse"]},
        "models": {
            name: {
                "precision": round(float(precision[name].mean()), 4),
                "ndcg": round(float(ndcg[name].mean()), 4),
                "users_with_hit": int((precision[name] > 0).sum()),
                "movies_recommended": movies[name],
            }
            for name in MODELS
        },
        "new_against": {
            name: compare(precision, ndcg, "new", name) for name in ("popularity", "old")
        },
        "tastes": [
            {"genre": genre, "users": count}
            | {name: round(in_genre[name].get(genre, 0) / count, 4) for name in MODELS}
            for genre, count in sorted(fans.items(), key=lambda x: (-x[1], x[0]))
        ],
    }
    text = json.dumps(results, indent=2)
    (out / "evaluation.json").write_text(text + "\n")
    print(text)
    print(f"\nSaved to {out / 'evaluation.json'}")
    if args.publish:
        publish(results)
        print(f"Published to {PUBLISHED}")
    else:
        print("The website was not changed. Use --publish to update its results page.")


if __name__ == "__main__":
    main()
