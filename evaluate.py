"""
Compare ALS with the popularity baseline, user by user, for the website's results page.

Run step1_baseline.py and step2_als.py first, then:
    python evaluate.py              save the numbers to output/evaluation.json
    python evaluate.py --publish    also update the website's results page

It uses the files that steps 1 and 2 saved, so nothing is trained again.
--publish changes website/app/results/results.json. Commit that file, so the
page works without Spark or the API. It has totals only, no MovieLens data.
It can hold several datasets. Publishing one leaves the others as they were.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from step1_baseline import RELEVANT_RATING, load, movie_stats, recommend_popular

SAMPLES = 10_000  # for the confidence interval
PUBLISHED = Path(__file__).resolve().parent / "website/app/results/results.json"


def parse_args():
    p = argparse.ArgumentParser(description="Compare ALS with the baseline")
    p.add_argument("--out", default="output", help="folder that steps 1 and 2 saved to")
    p.add_argument("--publish", action="store_true", help="also update the website's results page")
    p.add_argument("--pool", type=int, default=500, help="the --pool used in step 1")
    p.add_argument("--memory", default="2g", help="Spark driver memory")
    return p.parse_args()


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
    liked = test.filter(F.col("rating") >= RELEVANT_RATING)
    relevant = defaultdict(set)
    for r in liked.select("userId", "movieId").orderBy("userId", "movieId").collect():
        relevant[r["userId"]].add(r["movieId"])
    users = liked.select("userId").distinct()
    stats, _ = movie_stats(train)

    popular_lists = top_lists(recommend_popular(train, users, stats, k, args.pool), users, k)
    als_lists = top_lists(spark.read.parquet(str(out / "recommendations")), users, k)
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

    base_precision, base_ndcg = score(popular_lists, relevant, k)
    als_precision, als_ndcg = score(als_lists, relevant, k)
    check("Baseline precision", base_precision.mean(), baseline["precision_at_k"])
    check("Baseline NDCG", base_ndcg.mean(), baseline["ndcg_at_k"])
    check("ALS precision", als_precision.mean(), als["precision_at_k"])
    check("ALS NDCG", als_ndcg.mean(), als["ndcg_at_k"])

    gain = als_ndcg - base_ndcg
    same = np.isclose(gain, 0)
    low, high = confidence_interval(gain)

    def pair(base, model):
        return {"baseline": base, "als": model}

    def distinct(lists):
        return len({movie for movies in lists.values() for movie in movies})

    results = {
        "name": Path(baseline["data"]).name,
        "size": size,
        "k": k,
        "train_ratings": baseline["train_ratings"],
        "test_ratings": baseline["test_ratings"],
        "users_scored": len(relevant),
        "rmse": pair(baseline["rmse"], als["rmse"]),
        "precision": pair(baseline["precision_at_k"], als["precision_at_k"]),
        "ndcg": pair(baseline["ndcg_at_k"], als["ndcg_at_k"]),
        "users_with_hit": pair(int((base_precision > 0).sum()), int((als_precision > 0).sum())),
        "movies_recommended": pair(distinct(popular_lists), distinct(als_lists)),
        "ndcg_gain": {
            "mean": round(float(gain.mean()), 4),
            "low": round(float(low), 4),
            "high": round(float(high), 4),
        },
        "users_by_ndcg": {
            "better": int(((gain > 0) & ~same).sum()),
            "same": int(same.sum()),
            "worse": int(((gain < 0) & ~same).sum()),
        },
        # All of these are also in "same", because both of their scores are 0
        "users_without_hit": int(((base_precision == 0) & (als_precision == 0)).sum()),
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
