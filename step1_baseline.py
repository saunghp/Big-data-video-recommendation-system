"""
Step 1: explore MovieLens and build the popularity baseline.

Run from your project folder:
    python step1_baseline.py
    python step1_baseline.py --data data/ml-32m --memory 8g

What it does:
    1. Loads ratings.csv and movies.csv, and prints basic statistics
    2. Splits each user's ratings by time (oldest 80% train, newest 20% test)
    3. Scores a simple baseline: movie averages for RMSE, and the most
       popular unseen movies for Precision@K and NDCG@K
    4. Saves the split and the scores, so ALS in step 2 is compared fairly
"""

import argparse
import json
from pathlib import Path

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

RATINGS_SCHEMA = "userId INT, movieId INT, rating FLOAT, timestamp LONG"
MOVIES_SCHEMA = "movieId INT, title STRING, genres STRING"

RELEVANT_RATING = 4.0  # a test rating this high counts as "the user liked it"
DAMPING = 10  # pulls the average of rarely rated movies towards the global mean


def parse_args():
    p = argparse.ArgumentParser(description="MovieLens popularity baseline")
    p.add_argument("--data", default="data/ml-latest-small", help="unzipped MovieLens folder")
    p.add_argument("--out", default="output", help="where to save results")
    p.add_argument("--k", type=int, default=10, help="recommendations per user")
    p.add_argument("--pool", type=int, default=500, help="popular movies to pick from")
    p.add_argument("--memory", default="4g", help="Spark driver memory")
    return p.parse_args()


def load(spark, folder):
    for name in ("ratings.csv", "movies.csv"):
        if not (folder / name).exists():
            raise SystemExit(f"Cannot find {folder / name}. Check the --data path.")
    ratings = spark.read.csv(str(folder / "ratings.csv"), header=True, schema=RATINGS_SCHEMA)
    # escape='"' handles titles that contain commas and quotes
    movies = spark.read.csv(
        str(folder / "movies.csv"), header=True, schema=MOVIES_SCHEMA, escape='"'
    )
    ratings = ratings.dropna().dropDuplicates(["userId", "movieId"])
    return ratings, movies


def explore(ratings, movies):
    s = ratings.agg(
        F.count("*").alias("n"),
        F.countDistinct("userId").alias("users"),
        F.countDistinct("movieId").alias("movies"),
        F.avg("rating").alias("mean"),
    ).first()
    filled = s["n"] / (s["users"] * s["movies"])
    print("\n=== Dataset ===")
    print(f"Ratings: {s['n']:,}")
    print(f"Users:   {s['users']:,}")
    print(f"Movies:  {s['movies']:,}")
    print(f"Average rating: {s['mean']:.2f}")
    print(f"Sparsity: {1 - filled:.2%} of user/movie pairs have no rating")

    print("\nRating distribution")
    ratings.groupBy("rating").count().orderBy("rating").show()

    print("Most common genres")
    (
        movies.select(F.explode(F.split("genres", r"\|")).alias("genre"))
        .groupBy("genre").count().orderBy(F.desc("count")).show(10, truncate=False)
    )


def split_by_time(ratings):
    """Train on each user's past and test on their most recent ratings."""
    w = Window.partitionBy("userId").orderBy("timestamp", "movieId")
    ranked = ratings.withColumn("pos", F.percent_rank().over(w))
    train = ranked.filter("pos < 0.8").drop("pos")
    test = ranked.filter("pos >= 0.8").drop("pos")
    return train, test


def movie_stats(train):
    mean = train.agg(F.avg("rating")).first()[0]
    stats = train.groupBy("movieId").agg(
        F.count("*").alias("num_ratings"),
        ((F.sum("rating") + DAMPING * mean) / (F.count("*") + DAMPING)).alias("score"),
    )
    return stats, mean


def baseline_rmse(test, stats, mean):
    """Predict every rating as the movie's average (global mean if unseen)."""
    pred = test.join(stats, "movieId", "left").withColumn(
        "prediction", F.coalesce("score", F.lit(mean))
    )
    return pred.agg(F.sqrt(F.avg(F.pow(F.col("rating") - F.col("prediction"), 2)))).first()[0]


def recommend_popular(train, users, stats, k, pool):
    """Top K most rated movies that each user has not rated yet."""
    popular = stats.orderBy(F.desc("num_ratings"), "movieId").limit(pool)
    seen = train.select("userId", "movieId")
    w = Window.partitionBy("userId").orderBy(F.desc("num_ratings"), "movieId")
    return (
        users.crossJoin(F.broadcast(popular))
        .join(seen, ["userId", "movieId"], "left_anti")
        .withColumn("rank", F.row_number().over(w))
        .filter(F.col("rank") <= k)
        .select("userId", "movieId", "rank")
    )


def ranking_metrics(recs, relevant, k):
    """Mean Precision@K and NDCG@K. Reuse this function for ALS in step 2."""
    hits = (
        recs.join(relevant, ["userId", "movieId"])
        .groupBy("userId")
        .agg(F.count("*").alias("hits"), F.sum(1 / F.log2(F.col("rank") + 1)).alias("dcg"))
    )
    # Best possible DCG when a user has 1, 2, ... K relevant movies
    ideal = F.expr(
        f"aggregate(sequence(1, least(n_relevant, {k})), 0D, (acc, i) -> acc + 1 / log2(i + 1))"
    )
    row = (
        relevant.groupBy("userId")
        .agg(F.count("*").cast("int").alias("n_relevant"))
        .join(hits, "userId", "left")
        .fillna(0, ["hits", "dcg"])
        .agg(F.avg(F.col("hits") / k), F.avg(F.col("dcg") / ideal))
        .first()
    )
    return row[0], row[1]


def main():
    args = parse_args()
    out = Path(args.out)
    spark = (
        SparkSession.builder.appName("MovieLensBaseline")
        .master("local[*]")
        .config("spark.driver.memory", args.memory)
        .config("spark.sql.shuffle.partitions", "16")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    ratings, movies = load(spark, Path(args.data))
    ratings.cache()
    explore(ratings, movies)

    # Save the split, then read it back so later steps use the same rows
    train, test = split_by_time(ratings)
    train.write.mode("overwrite").parquet(str(out / "train"))
    test.write.mode("overwrite").parquet(str(out / "test"))
    ratings.unpersist()
    train = spark.read.parquet(str(out / "train"))
    test = spark.read.parquet(str(out / "test"))

    stats, mean = movie_stats(train)
    stats.cache()

    print("Most popular movies (training data)")
    (
        stats.join(movies, "movieId")
        .select("title", "num_ratings", F.round("score", 2).alias("avg_rating"))
        .orderBy(F.desc("num_ratings")).show(10, truncate=False)
    )

    # Only users who liked something in the test period can be scored
    relevant = test.filter(F.col("rating") >= RELEVANT_RATING).select("userId", "movieId").cache()
    users = relevant.select("userId").distinct()
    recs = recommend_popular(train, users, stats, args.k, args.pool)

    rmse = baseline_rmse(test, stats, mean)
    precision, ndcg = ranking_metrics(recs, relevant, args.k)
    results = {
        "model": "popularity_baseline",
        "data": args.data,
        "k": args.k,
        "train_ratings": train.count(),
        "test_ratings": test.count(),
        "users_scored": users.count(),
        "rmse": round(rmse, 4),
        "precision_at_k": round(precision, 4),
        "ndcg_at_k": round(ndcg, 4),
    }
    (out / "baseline_metrics.json").write_text(json.dumps(results, indent=2))

    print("=== Baseline to beat ===")
    print(f"RMSE:         {rmse:.4f}  (lower is better)")
    print(f"Precision@{args.k}: {precision:.4f}  (higher is better)")
    print(f"NDCG@{args.k}:      {ndcg:.4f}  (higher is better)")
    print(f"\nSaved to {out.resolve()}")
    spark.stop()


if __name__ == "__main__":
    main()
