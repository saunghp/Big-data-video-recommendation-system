"""
The offline job: retrain on everything, including new likes, and publish the result.

    python retrain.py                    run once now
    python retrain.py --every-hours 24   keep running, and retrain once a day

Steps 1 and 2 measure how good the model is, so they hold back 20% of the ratings.
This job makes the model that the website uses, so it learns from all of them.

If a run fails, the website keeps the previous model.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import psycopg
import redis
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from likes import create_likes_table
from step1_baseline import load
from step2_als import IMPLICIT_DEFAULT, fit_als, recommend

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
LIKE_RATING = 5.0  # a like counts as a five star rating
KEEP_RUNS = 2


def parse_args():
    p = argparse.ArgumentParser(description="Retrain the live model")
    p.add_argument("--data", default="data/ml-latest-small", help="unzipped MovieLens folder")
    p.add_argument("--out", default="output", help="results folder")
    p.add_argument("--db", default="dbname=video_recommender", help="PostgreSQL connection")
    p.add_argument("--k", type=int, default=50,
                   help="recommendations per user. The website shows 10, the rest fill gaps")
    p.add_argument("--memory", default="2g", help="Spark driver memory")
    p.add_argument("--every-hours", type=float, help="keep running and retrain this often")
    return p.parse_args()


def train(args, run):
    with psycopg.connect(args.db) as conn:
        create_likes_table(conn)
        likes = conn.execute(
            "SELECT user_id, movie_id, extract(epoch FROM liked_at)::bigint FROM likes"
        ).fetchall()

    spark = (
        SparkSession.builder.appName("Retrain")
        .master("local[*]")
        .config("spark.driver.memory", args.memory)
        .config("spark.sql.shuffle.partitions", "16")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    ratings, _ = load(spark, Path(args.data))
    if likes:
        rows = [(user, movie, LIKE_RATING, at) for user, movie, at in likes]
        ratings = (
            ratings.unionByName(spark.createDataFrame(rows, ratings.schema))
            .groupBy("userId", "movieId")
            .agg(F.max("rating").alias("rating"), F.max("timestamp").alias("timestamp"))
        )
    ratings.write.parquet(str(run / "train"))
    ratings = spark.read.parquet(str(run / "train")).cache()

    metrics = Path(args.out) / "als_metrics.json"
    params = (
        json.loads(metrics.read_text())["implicit_params"] if metrics.exists() else IMPLICIT_DEFAULT
    )
    print(f"Training on {ratings.count():,} ratings, {len(likes):,} from new likes", flush=True)
    model = fit_als(ratings, params, implicit=True)
    model.save(str(run / "als_implicit"))
    users = ratings.select("userId").distinct()
    recommend(spark, model, ratings, users, args.k).write.parquet(str(run / "recommendations"))
    spark.stop()


def publish(args, run):
    # Step 3 replaces the PostgreSQL tables in one transaction
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("step3_save_to_db.py")),
         "--data", args.data, "--out", str(run), "--db", args.db, "--memory", args.memory],
        check=True,
    )
    # Point "production" at the new run in one step. The stream notices the change.
    link = Path(args.out) / "production.new"
    link.unlink(missing_ok=True)
    link.symlink_to(run.resolve())
    link.replace(Path(args.out) / "production")

    # The new model already knows these likes, so drop the old live lists
    try:
        store = redis.from_url(REDIS_URL, socket_connect_timeout=2)
        for key in store.scan_iter("recs:user:*"):
            store.delete(key)
    except redis.RedisError as e:
        print(f"Redis was not cleared: {e}")


def run_once(args):
    runs = Path(args.out) / "runs"
    run = runs / datetime.now().strftime("%Y%m%d-%H%M%S")
    run.mkdir(parents=True)
    try:
        train(args, run)
        publish(args, run)
    except BaseException:
        shutil.rmtree(run, ignore_errors=True)
        raise
    for old in sorted(runs.iterdir())[:-KEEP_RUNS]:
        shutil.rmtree(old)
    print(f"Published the new model at {datetime.now():%Y-%m-%d %H:%M}", flush=True)


def run_forever(args):
    """Each run is a separate process, so Spark gives its memory back in between."""
    command = [sys.executable, __file__]
    for name in ("data", "out", "db", "k", "memory"):
        command += [f"--{name}", str(getattr(args, name))]
    production = Path(args.out) / "production"
    while True:
        # A run that was missed because the computer was off starts right away
        last = production.lstat().st_mtime if production.is_symlink() else 0
        due = last + args.every_hours * 3600
        if due > time.time():
            print(f"Next retrain: {datetime.fromtimestamp(due):%Y-%m-%d %H:%M}", flush=True)
            while due > time.time():
                time.sleep(min(60, max(0.1, due - time.time())))
        if subprocess.run(command).returncode != 0:
            print("Retraining failed. The website keeps the old model. Retry in 1 hour.", flush=True)
            time.sleep(3600)


if __name__ == "__main__":
    arguments = parse_args()
    try:
        run_forever(arguments) if arguments.every_hours else run_once(arguments)
    except KeyboardInterrupt:
        print("\nStopped")
