"""
Step 2: train ALS collaborative filtering and compare it with the baseline.

Run step1_baseline.py first, then:
    pip install numpy
    python step2_als.py
    python step2_als.py --skip-tuning        (faster, uses the default settings)

Two ALS models are trained, because the two scores ask different questions:
    explicit ALS: "what rating would this user give?"         scored by RMSE
    implicit ALS: "which movies will this user go on to like?" scored by
                  Precision@K and NDCG@K, and used for the recommendations

Settings are chosen on a validation split taken from the training data.
The test set is only used once, at the end.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from pyspark.ml.recommendation import ALS
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from step1_baseline import (
    MOVIES_SCHEMA,
    RELEVANT_RATING,
    movie_stats,
    ranking_metrics,
    split_by_time,
)

EXPLICIT_DEFAULT = {"rank": 10, "regParam": 0.2}
IMPLICIT_DEFAULT = {"rank": 30, "regParam": 0.1, "alpha": 1.0}

EXPLICIT_GRID = [{"rank": r, "regParam": g} for r in (10, 30) for g in (0.1, 0.2)]
IMPLICIT_GRID = [
    {"rank": r, "regParam": 0.1, "alpha": a} for r in (10, 30) for a in (1.0, 10.0)
]


def parse_args():
    p = argparse.ArgumentParser(description="ALS recommendations for MovieLens")
    p.add_argument("--data", default="data/ml-latest-small", help="unzipped MovieLens folder")
    p.add_argument("--out", default="output", help="folder that step 1 saved to")
    p.add_argument("--k", type=int, default=10, help="recommendations per user")
    p.add_argument("--memory", default="4g", help="Spark driver memory")
    p.add_argument("--skip-tuning", action="store_true", help="use the default settings")
    return p.parse_args()


def fit_als(train, params, implicit):
    return ALS(
        userCol="userId",
        itemCol="movieId",
        ratingCol="rating",
        implicitPrefs=implicit,
        maxIter=10,
        seed=42,
        **params,
    ).fit(train)


def als_rmse(model, train, test):
    """RMSE on every test row. Movies ALS never saw get the global mean."""
    _, mean = movie_stats(train)
    pred = model.transform(test).withColumn(
        "prediction", F.coalesce(F.nanvl("prediction", F.lit(None)), F.lit(mean))
    )
    # Real ratings are always between 0.5 and 5
    pred = pred.withColumn("prediction", F.least(F.greatest("prediction", F.lit(0.5)), F.lit(5.0)))
    return pred.agg(F.sqrt(F.avg(F.pow(F.col("rating") - F.col("prediction"), 2)))).first()[0]


def recommend(spark, model, train, users, k):
    """Top K movies per user, leaving out everything they already rated."""
    items = model.itemFactors.orderBy("id").collect()
    shared = spark.sparkContext.broadcast(
        (
            np.array([r["id"] for r in items]),
            np.array([r["features"] for r in items], dtype=np.float32),
        )
    )

    def score(rows):
        ids, factors = shared.value
        for row in rows:
            scores = factors @ np.array(row["features"], dtype=np.float32)
            scores[np.searchsorted(ids, row["seen"])] = -np.inf
            for rank, i in enumerate(np.argsort(-scores)[:k], start=1):
                if np.isfinite(scores[i]):
                    yield int(row["userId"]), int(ids[i]), rank, float(scores[i])

    seen = train.groupBy("userId").agg(F.collect_list("movieId").alias("seen"))
    rows = (
        users.join(model.userFactors.withColumnRenamed("id", "userId"), "userId")
        .join(seen, "userId")
        .rdd.mapPartitions(score)
    )
    return spark.createDataFrame(rows, "userId INT, movieId INT, rank INT, score DOUBLE")


def liked(df):
    return df.filter(F.col("rating") >= RELEVANT_RATING).select("userId", "movieId")


def ranking_scores(spark, model, train, test, k):
    relevant = liked(test).cache()
    recs = recommend(spark, model, train, relevant.select("userId").distinct(), k)
    result = ranking_metrics(recs, relevant, k)
    relevant.unpersist()
    return result


def tune(spark, train, k):
    fit_part, valid = split_by_time(train)
    fit_part, valid = fit_part.cache(), valid.cache()

    print("\n=== Tuning explicit ALS (lower RMSE is better) ===")
    explicit = []
    for params in EXPLICIT_GRID:
        rmse = als_rmse(fit_als(fit_part, params, False), fit_part, valid)
        explicit.append((rmse, params))
        print(f"RMSE {rmse:.4f}  {params}")

    print("\n=== Tuning implicit ALS (higher NDCG is better) ===")
    implicit = []
    for params in IMPLICIT_GRID:
        _, ndcg = ranking_scores(spark, fit_als(fit_part, params, True), fit_part, valid, k)
        implicit.append((ndcg, params))
        print(f"NDCG {ndcg:.4f}  {params}")

    fit_part.unpersist()
    valid.unpersist()
    return min(explicit, key=lambda x: x[0])[1], max(implicit, key=lambda x: x[0])[1]


def show_example(train, recs, movies):
    """Show one user's favourites next to what ALS suggests for them."""
    user = train.groupBy("userId").count().filter("count >= 50").orderBy("userId").first()
    user = user["userId"] if user else train.first()["userId"]
    print(f"\nUser {user} rated these highest")
    (
        train.filter(F.col("userId") == user).join(movies, "movieId")
        .orderBy(F.desc("rating"), F.desc("timestamp"))
        .select("title", "genres", "rating").show(5, truncate=50)
    )
    print(f"ALS recommends for user {user}")
    (
        recs.filter(F.col("userId") == user).join(movies, "movieId")
        .orderBy("rank").select("rank", "title", "genres").show(10, truncate=50)
    )


def main():
    args = parse_args()
    out = Path(args.out)
    baseline_file = out / "baseline_metrics.json"
    if not baseline_file.exists():
        raise SystemExit("Run step1_baseline.py first. It creates the train and test split.")
    baseline = json.loads(baseline_file.read_text())
    if (baseline["data"], baseline["k"]) != (args.data, args.k):
        raise SystemExit(
            f"Step 1 used --data {baseline['data']} --k {baseline['k']}. Use the same values here."
        )

    spark = (
        SparkSession.builder.appName("MovieLensALS")
        .master("local[*]")
        .config("spark.driver.memory", args.memory)
        .config("spark.sql.shuffle.partitions", "16")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    train = spark.read.parquet(str(out / "train")).cache()
    test = spark.read.parquet(str(out / "test")).cache()
    movies = spark.read.csv(
        str(Path(args.data) / "movies.csv"), header=True, schema=MOVIES_SCHEMA, escape='"'
    )

    if args.skip_tuning:
        explicit_params, implicit_params = EXPLICIT_DEFAULT, IMPLICIT_DEFAULT
    else:
        explicit_params, implicit_params = tune(spark, train, args.k)

    print("\nTraining the final models...")
    explicit = fit_als(train, explicit_params, False)
    implicit = fit_als(train, implicit_params, True)
    rmse = als_rmse(explicit, train, test)
    precision, ndcg = ranking_scores(spark, implicit, train, test, args.k)

    # Save everything step 3 needs
    explicit.write().overwrite().save(str(out / "als_explicit"))
    implicit.write().overwrite().save(str(out / "als_implicit"))
    all_users = train.select("userId").distinct()
    recommend(spark, implicit, train, all_users, args.k).write.mode("overwrite").parquet(
        str(out / "recommendations")
    )
    recs = spark.read.parquet(str(out / "recommendations"))
    show_example(train, recs, movies)

    results = {
        "model": "als",
        "data": args.data,
        "k": args.k,
        "explicit_params": explicit_params,
        "implicit_params": implicit_params,
        "rmse": round(rmse, 4),
        "precision_at_k": round(precision, 4),
        "ndcg_at_k": round(ndcg, 4),
    }
    (out / "als_metrics.json").write_text(json.dumps(results, indent=2))

    print("=== Baseline vs ALS (test data) ===")
    print(f"{'':14}{'Baseline':>10}{'ALS':>10}   Winner")
    for label, key, lower_wins in (
        ("RMSE", "rmse", True),
        (f"Precision@{args.k}", "precision_at_k", False),
        (f"NDCG@{args.k}", "ndcg_at_k", False),
    ):
        b, a = baseline[key], results[key]
        winner = "Tie" if a == b else "ALS" if (a < b) == lower_wins else "Baseline"
        print(f"{label:14}{b:>10.4f}{a:>10.4f}   {winner}")
    print(f"\nSaved to {out.resolve()}")
    spark.stop()


if __name__ == "__main__":
    main()
