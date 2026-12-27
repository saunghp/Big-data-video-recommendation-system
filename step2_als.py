"""
Step 2: train ALS collaborative filtering and compare it with the baseline.

Run step1_baseline.py first, then:
    pip install numpy
    python step2_als.py
    python step2_als.py --skip-tuning        (faster, uses the default settings)

Two kinds of ALS models are trained, because the two scores ask different questions:
    explicit ALS: "what rating would this user give?"         scored by RMSE
    implicit ALS: "which movies will this user go on to like?" scored by
                  Precision@K and NDCG@K, and used for the recommendations

The settings of explicit ALS are chosen here, on a validation split taken from the training
data. Those of implicit ALS were chosen in the same way by experiment.py. The old implicit
model is trained too, to show on the results page how much the new one adds.
"""

import argparse
import atexit
import json
import shutil
import tempfile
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

# The implicit models. LIVE is the one that the website uses. To go back to the old model, set
# it to "old", run "python retrain.py", and restart start.sh.
# min_rating: lower ratings are not used for training
# live_weight: how much ALS scores count in step5_stream.py, next to similar movies. The new
# model's scores are about half as high, so they count double
MODELS = {
    "old": {
        "rank": 10, "regParam": 0.1, "alpha": 1.0, "maxIter": 10,
        "min_rating": 0.5, "live_weight": 1.0,
    },
    # Learns only from ratings of 3.5 or higher, so a movie that somebody disliked
    # doesn't count as one that they chose
    "new": {
        "rank": 80, "regParam": 0.1, "alpha": 0.1, "maxIter": 20,
        "min_rating": 3.5, "live_weight": 2.0,
    },
}
LIVE = "new"

EXPLICIT_GRID = [{"rank": r, "regParam": g} for r in (10, 30) for g in (0.1, 0.2)]


def parse_args():
    p = argparse.ArgumentParser(description="ALS recommendations for MovieLens")
    p.add_argument("--data", default="data/ml-latest-small", help="unzipped MovieLens folder")
    p.add_argument("--out", default="output", help="folder that step 1 saved to")
    p.add_argument("--k", type=int, default=10, help="recommendations per user")
    p.add_argument("--memory", default="4g", help="Spark driver memory")
    p.add_argument("--skip-tuning", action="store_true", help="use the default settings")
    return p.parse_args()


def use_checkpoints(context):
    """
    Spark remembers every step since the last checkpoint. After 20 iterations that chain can
    be too long for it, and training crashes. ALS makes a checkpoint every 10 iterations if
    there is a folder for them.
    """
    if not context.getCheckpointDir():
        folder = tempfile.mkdtemp(prefix="als-checkpoints-")
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
        context.setCheckpointDir(folder)


def fit_als(train, params, implicit):
    use_checkpoints(train.sparkSession.sparkContext)
    return ALS(
        userCol="userId",
        itemCol="movieId",
        ratingCol="rating",
        implicitPrefs=implicit,
        seed=42,
        **{"maxIter": 10, **params},
    ).fit(train)


def fit_implicit(train, model):
    """One of MODELS. Give it all ratings: it leaves out the low ones itself."""
    settings = MODELS[model]
    params = {k: settings[k] for k in ("rank", "regParam", "alpha", "maxIter")}
    return fit_als(train.filter(F.col("rating") >= settings["min_rating"]), params, implicit=True)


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
    """
    Top K movies per user, leaving out everything they already rated. `train` has all
    ratings. Users that the model doesn't know, because they have no high ratings, get the
    most rated movies, with a score of 0.
    """
    popular = train.groupBy("movieId").count().orderBy(F.desc("count"), "movieId")
    items = model.itemFactors.orderBy("id").collect()
    shared = spark.sparkContext.broadcast(
        (
            np.array([r["id"] for r in items]),
            np.array([r["features"] for r in items], dtype=np.float32),
            [r["movieId"] for r in popular.collect()],
        )
    )

    def score(rows):
        ids, factors, most_rated = shared.value
        for row in rows:
            seen = set(row["seen"])
            if row["features"] is None:
                best = [movie for movie in most_rated if movie not in seen][:k]
                for rank, movie in enumerate(best, start=1):
                    yield int(row["userId"]), int(movie), rank, 0.0
                continue
            scores = factors @ np.array(row["features"], dtype=np.float32)
            scores[np.isin(ids, row["seen"])] = -np.inf  # the model may not know them all
            for rank, i in enumerate(np.argsort(-scores)[:k], start=1):
                if np.isfinite(scores[i]):
                    yield int(row["userId"]), int(ids[i]), rank, float(scores[i])

    seen = train.groupBy("userId").agg(F.collect_list("movieId").alias("seen"))
    rows = (
        users.join(model.userFactors.withColumnRenamed("id", "userId"), "userId", "left")
        .join(seen, "userId")
        .rdd.mapPartitions(score)
    )
    return spark.createDataFrame(rows, "userId INT, movieId INT, rank INT, score DOUBLE")


def liked(df):
    return df.filter(F.col("rating") >= RELEVANT_RATING).select("userId", "movieId")


def tune(spark, train):
    fit_part, valid = split_by_time(train)
    fit_part, valid = fit_part.cache(), valid.cache()

    print("\n=== Tuning explicit ALS (lower RMSE is better) ===")
    explicit = []
    for params in EXPLICIT_GRID:
        rmse = als_rmse(fit_als(fit_part, params, False), fit_part, valid)
        explicit.append((rmse, params))
        print(f"RMSE {rmse:.4f}  {params}")

    fit_part.unpersist()
    valid.unpersist()
    return min(explicit, key=lambda x: x[0])[1]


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

    explicit_params = EXPLICIT_DEFAULT if args.skip_tuning else tune(spark, train)

    print("\nTraining the final models...")
    explicit = fit_als(train, explicit_params, False)
    rmse = als_rmse(explicit, train, test)
    explicit.write().overwrite().save(str(out / "als_explicit"))

    relevant = liked(test).cache()
    all_users = train.select("userId").distinct()
    scores = {}
    for name, settings in MODELS.items():
        model = fit_implicit(train, name)
        recs = recommend(spark, model, train, all_users, args.k).cache()
        precision, ndcg = ranking_metrics(recs, relevant, args.k)
        scores[name] = {
            "params": settings,
            "precision_at_k": round(precision, 4),
            "ndcg_at_k": round(ndcg, 4),
        }
        recs.write.mode("overwrite").parquet(str(out / f"recommendations_{name}"))
        if name == LIVE:  # step 3 needs these
            model.write().overwrite().save(str(out / "als_implicit"))
            recs.write.mode("overwrite").parquet(str(out / "recommendations"))
    recs = spark.read.parquet(str(out / "recommendations"))
    show_example(train, recs, movies)

    results = {
        "model": "als",
        "data": args.data,
        "k": args.k,
        "explicit_params": explicit_params,
        "rmse": round(rmse, 4),
        "live": LIVE,
        "implicit": scores,
    }
    (out / "als_metrics.json").write_text(json.dumps(results, indent=2))

    print("=== Test data ===")
    print(f"{'':14}{'Popularity':>11}{'Old ALS':>9}{'New ALS':>9}")
    for label, key in ((f"Precision@{args.k}", "precision_at_k"), (f"NDCG@{args.k}", "ndcg_at_k")):
        old, new = scores["old"][key], scores["new"][key]
        print(f"{label:14}{baseline[key]:>11.4f}{old:>9.4f}{new:>9.4f}")
    print(f"RMSE: {baseline['rmse']:.4f} with movie averages, {rmse:.4f} with explicit ALS")
    print(f"\nSaved to {out.resolve()}")
    spark.stop()


if __name__ == "__main__":
    main()
