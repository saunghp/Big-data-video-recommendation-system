"""
The offline job: retrain on everything, including new likes, and publish the result.

    python retrain.py                    run once now
    python retrain.py --every-hours 24   keep running, and retrain once a day
    python retrain.py --at 04:00         keep running, and retrain at this time every day

Steps 1 and 2 measure how good the model is, so they hold back 20% of the ratings.
This job makes the model that the website uses, so it learns from all of them.

ALS can't learn much about a guest from a few likes, so guests join the training once
they have 20. Until then the stream makes their lists from similar movies.

LIVE in step2_als.py says which model to train. If a run fails, the website keeps the
previous one.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
import redis
from confluent_kafka import KafkaException, Producer
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from guests import FIRST_GUEST, KEEP_DAYS, MIN_LIKES, create_guests_table, delete_old_guests
from likes import create_dismissed_table, create_likes_table
from step1_baseline import load
from step2_als import LIVE, fit_implicit, recommend

KAFKA = os.environ.get("KAFKA_SERVERS", "localhost:9092")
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
    repeat = p.add_mutually_exclusive_group()
    repeat.add_argument("--every-hours", type=float, help="keep running and retrain this often")
    repeat.add_argument("--at", type=lambda text: datetime.strptime(text, "%H:%M").time(),
                        help="keep running and retrain at this time of the day, like 04:00")
    return p.parse_args()


def train(args, run):
    """Returns the guests that the new model knows."""
    with psycopg.connect(args.db) as conn:
        likes = conn.execute(
            """SELECT user_id, movie_id, extract(epoch FROM liked_at)::bigint FROM likes
               WHERE user_id IN (SELECT guest_id FROM guests JOIN likes ON user_id = guest_id
                                 GROUP BY guest_id HAVING count(*) >= %s)""",
            (MIN_LIKES,),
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

    # This has all ratings, because rated movies are hidden even if the model leaves them out
    print(f"Training the {LIVE} model from {ratings.count():,} ratings, "
          f"{len(likes):,} from guests", flush=True)
    model = fit_implicit(ratings, LIVE)
    model.save(str(run / "als_implicit"))
    users = ratings.select("userId").distinct()
    recommend(spark, model, ratings, users, args.k).write.parquet(str(run / "recommendations"))
    spark.stop()
    return {user for user, _, _ in likes}


def publish(args, run, trained):
    # Step 3 replaces the PostgreSQL tables in one transaction
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("step3_save_to_db.py")),
         "--data", args.data, "--out", str(run), "--db", args.db, "--memory", args.memory],
        check=True,
    )
    # Point "production" at the new run in one step.
    link = Path(args.out) / "production.new"
    link.unlink(missing_ok=True)
    link.symlink_to(run.resolve())
    link.replace(Path(args.out) / "production")

    with psycopg.connect(args.db) as conn:
        # Forget guests who were deleted while the model was training
        for table in ("recommendations", "rated_movies"):
            conn.execute(
                f"""DELETE FROM {table} WHERE user_id >= %s
                    AND user_id NOT IN (SELECT guest_id FROM guests)""",
                (FIRST_GUEST,),
            )
        # Lists last 7 days, so guests who were away longer get a new one when they return
        untrained = {
            guest
            for guest, in conn.execute(
                """SELECT guest_id FROM guests WHERE last_visit > now() - interval '7 days'
                   AND EXISTS (SELECT 1 FROM likes WHERE user_id = guest_id)"""
            )
        } - trained

    # The new model already knows the trained guests' likes, so drop their live lists
    try:
        store = redis.from_url(REDIS_URL, socket_connect_timeout=2, decode_responses=True)
        for key in store.scan_iter("recs:user:*"):
            if int(key.rsplit(":", 1)[1]) not in untrained:
                store.delete(key)
    except redis.RedisError as e:
        print(f"Redis was not cleared: {e}")

    # The others keep theirs until the stream has made a new one with the new model
    try:
        producer = Producer({"bootstrap.servers": KAFKA, "log_level": 0})
        for guest in untrained:
            event = {"user_id": guest, "type": "refresh", "ts": int(time.time() * 1000)}
            producer.produce("events", key=str(guest), value=json.dumps(event))
            producer.poll(0)
        if producer.flush(10):
            print("Kafka is not running, so some guests keep their old lists")
    except (KafkaException, BufferError) as e:
        print(f"Some guests keep their old lists: {e}")


def run_once(args):
    with psycopg.connect(args.db) as conn:
        create_likes_table(conn)
        create_dismissed_table(conn)
        create_guests_table(conn)
        if deleted := delete_old_guests(conn):
            print(f"Deleted {deleted} guest(s) after {KEEP_DAYS} days without a visit", flush=True)
    runs = Path(args.out) / "runs"
    run = runs / datetime.now().strftime("%Y%m%d-%H%M%S")
    run.mkdir(parents=True)
    try:
        trained = train(args, run)
        publish(args, run, trained)
    except BaseException:
        shutil.rmtree(run, ignore_errors=True)
        raise
    for old in sorted(runs.iterdir())[:-KEEP_RUNS]:
        shutil.rmtree(old)
    print(f"Published the new model at {datetime.now():%Y-%m-%d %H:%M}", flush=True)


def next_run(args, production):
    if args.at:
        # A run that was missed because the computer was off is skipped
        due = datetime.combine(datetime.now(), args.at)
        if due <= datetime.now():
            due += timedelta(days=1)
        return due.timestamp()
    # A run that was missed starts right away
    last = production.lstat().st_mtime if production.is_symlink() else 0
    return last + args.every_hours * 3600


def run_forever(args):
    """Each run is a separate process, so Spark gives its memory back in between."""
    command = [sys.executable, __file__]
    for name in ("data", "out", "db", "k", "memory"):
        command += [f"--{name}", str(getattr(args, name))]
    production = Path(args.out) / "production"
    # Without a model the website has nothing to show, so the first run never waits
    due = next_run(args, production) if production.is_symlink() else time.time()
    while True:
        if due > time.time():
            print(f"Next retrain: {datetime.fromtimestamp(due):%Y-%m-%d %H:%M}", flush=True)
            while due > time.time():
                time.sleep(min(60, max(0.1, due - time.time())))
        if args.at and time.time() - due > 3600:  # the computer was asleep
            due = next_run(args, production)
        elif subprocess.run(command).returncode == 0:
            due = next_run(args, production)
        else:
            print("Retraining failed. The website keeps the old model. Retry in 1 hour.", flush=True)
            due = time.time() + 3600


if __name__ == "__main__":
    arguments = parse_args()
    try:
        run_forever(arguments) if arguments.every_hours or arguments.at else run_once(arguments)
    except KeyboardInterrupt:
        print("\nStopped")
