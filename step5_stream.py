"""
Step 5: real-time recommendations with Kafka, Spark Structured Streaming and Redis.

Start Kafka and Redis with "docker compose up -d" first, then:
    pip install confluent-kafka redis
    python step5_stream.py

For every "like" that arrives from Kafka:
    1. Save it to PostgreSQL, unless the guest has been deleted
    2. Score movies similar to the user's recent likes, and add their ALS scores
    3. Remove movies the user has already rated or liked
    4. Save the new list to Redis, where the API reads it. The website shows 10,
       and the rest take the place of movies that the user dismisses

An "unlike" event removes the like, and then does the same with the likes that are left.
A "refresh" event only makes the list again. It is sent when a guest has likes but no
list, and after a retrain.
"""

import argparse
import json
import os
import time
from pathlib import Path

import psycopg
import pyspark
import redis
from confluent_kafka import TopicCollection
from confluent_kafka.admin import AdminClient, NewTopic
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

from guests import create_guests_table, lock_guests
from likes import create_likes_table

KAFKA = os.environ.get("KAFKA_SERVERS", "localhost:9092")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
TOPIC = "events"
EVENT_SCHEMA = "user_id INT, movie_id INT, type STRING, ts LONG, liked_at LONG"

RECENT_LIKES = 20  # how many of the latest likes affect the result
DECAY = 0.85  # each older like counts 15% less than the one after it
ALS_MOVIES = 10  # how many of the saved ALS recommendations are scored
KEEP_SECONDS = 7 * 24 * 3600


def parse_args():
    p = argparse.ArgumentParser(description="Real-time recommendations")
    p.add_argument("--out", default="output", help="folder that the batch steps saved to")
    p.add_argument("--db", default="dbname=video_recommender", help="PostgreSQL connection")
    p.add_argument("--k", type=int, default=50, help="recommendations to save per user")
    p.add_argument("--memory", default="2g", help="Spark driver memory")
    return p.parse_args()


def create_topic():
    """Returns the topic's id, which changes if the topic is ever made again."""
    admin = AdminClient({"bootstrap.servers": KAFKA, "log_level": 0})
    for attempt in range(6):  # Kafka needs a little while to start
        try:
            if TOPIC not in admin.list_topics(timeout=10).topics:
                admin.create_topics([NewTopic(TOPIC, 3, 1)])[TOPIC].result(timeout=10)
            topics = admin.describe_topics(TopicCollection([TOPIC]), request_timeout=10)
            return topics[TOPIC].result(timeout=10).topic_id
        except Exception as e:
            error = e
            print("Waiting for Kafka...", flush=True)
            time.sleep(3)
    raise SystemExit(f"Cannot reach Kafka: {error}\nTry: docker compose up -d")


def checkpoint_folder(out, topic_id):
    """
    Where Spark remembers which messages it has read. A new topic counts from 0 again,
    so with the old topic's numbers Spark would skip likes. Each topic gets its own folder.
    """
    name = str(topic_id).replace("/", "_")  # an id can contain a slash
    return str(Path(out) / "checkpoints" / f"{TOPIC}-{name}")


def read_events(spark):
    return (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA)
        .option("subscribe", TOPIC)
        .option("startingOffsets", "earliest")  # for a new topic. After that, the checkpoint
        .option("maxOffsetsPerTrigger", 5000)
        .option("failOnDataLoss", "false")
        .load()
    )


def parse_events(events):
    return (
        events.select(
            F.from_json(F.col("value").cast("string"), EVENT_SCHEMA).alias("e"), "offset"
        )
        .select("e.*", "offset")
        .filter("user_id IS NOT NULL AND ts IS NOT NULL")
        .filter("type = 'refresh' OR (type IN ('like', 'unlike') AND movie_id IS NOT NULL)")
    )


def batch_folder(out):
    """The newest retrain if there is one, otherwise the results of steps 1 and 2."""
    production = Path(out) / "production"
    return (production if production.exists() else Path(out)).resolve()


def load_tables(spark, folder, db):
    """Batch results, kept in memory so updates are quick."""
    out = folder
    seen = spark.read.parquet(str(out / "train")).select("userId", "movieId").cache()
    base = (
        spark.read.parquet(str(out / "recommendations"))
        .filter(F.col("rank") <= ALS_MOVIES)
        .select("userId", "movieId", "score").cache()
    )
    with psycopg.connect(db) as conn:
        rows = conn.execute(
            "SELECT movie_id, similar_movie_id, similarity FROM similar_movies"
        ).fetchall()
    similar = spark.createDataFrame(rows, "likedId INT, movieId INT, similarity DOUBLE").cache()
    for table in (seen, base, similar):
        table.count()
    return seen, base, similar


def rerank(spark, likes, seen, base, similar, k):
    """likes: list of (userId, likedId, weight). A weight of 0 is only excluded."""
    likes = spark.createDataFrame(likes, "userId INT, likedId INT, weight DOUBLE").cache()
    users = likes.select("userId").distinct()

    from_likes = (
        likes.filter("weight > 0").join(similar, "likedId")
        .withColumn("score", F.col("weight") * F.col("similarity"))
        .select("userId", "movieId", "score", "likedId", F.col("score").alias("like_score"))
    )
    from_als = base.join(F.broadcast(users), "userId").select(
        "userId", "movieId", F.col("score").cast("double"),
        F.lit(None).cast("int").alias("likedId"), F.lit(0.0).alias("like_score"),
    )
    already_liked = likes.select("userId", F.col("likedId").alias("movieId"))
    already_seen = seen.join(F.broadcast(users), "userId")
    w = Window.partitionBy("userId").orderBy(F.desc("score"), "movieId")
    rows = (
        from_likes.unionByName(from_als)
        .groupBy("userId", "movieId")
        .agg(F.sum("score").alias("score"), F.max_by("likedId", "like_score").alias("because"))
        .join(already_seen, ["userId", "movieId"], "left_anti")
        .join(already_liked, ["userId", "movieId"], "left_anti")
        .withColumn("rank", F.row_number().over(w))
        .filter(F.col("rank") <= k)
        .orderBy("userId", "rank")
        .collect()
    )
    likes.unpersist()
    return rows


def make_batch_handler(spark, store, args):
    current = {"folder": batch_folder(args.out)}
    current["tables"] = load_tables(spark, current["folder"], args.db)

    def handle(batch, batch_id):
        # A guest's events share a partition, so the offset gives their order
        events = sorted(batch.collect(), key=lambda e: e["offset"])
        if not events:
            return
        start = time.time()

        # Switch to the new model if a retrain has finished
        folder = batch_folder(args.out)
        if folder != current["folder"]:
            for table in current["tables"]:
                table.unpersist()
            current.update(folder=folder, tables=load_tables(spark, folder, args.db))
            print("Loaded the newly trained model", flush=True)

        with psycopg.connect(args.db) as conn:
            # Deleting a guest waits until this is saved, and then removes it too
            guests = lock_guests(conn, {e["user_id"] for e in events})
            events = [e for e in events if e["user_id"] in guests]
            if not events:
                return
            # Only the last click on each movie counts
            changes = {(e["user_id"], e["movie_id"]): e for e in events if e["type"] != "refresh"}
            likes = [e for e in changes.values() if e["type"] == "like"]
            unlikes = [e for e in changes.values() if e["type"] == "unlike"]
            conn.cursor().executemany(
                "DELETE FROM likes WHERE user_id = %s AND movie_id = %s",
                [(e["user_id"], e["movie_id"]) for e in unlikes],
            )
            # Saving the same like twice changes nothing, so a retry is safe
            conn.cursor().executemany(
                """INSERT INTO likes VALUES (%s, %s, to_timestamp(%s / 1000.0))
                   ON CONFLICT (user_id, movie_id) DO UPDATE SET liked_at = excluded.liked_at""",
                [(e["user_id"], e["movie_id"], e["liked_at"] or e["ts"]) for e in likes],
            )
            liked = {}
            for user, movie in conn.execute(
                "SELECT user_id, movie_id FROM likes WHERE user_id = ANY(%s) ORDER BY liked_at DESC",
                (guests,),
            ):
                liked.setdefault(user, []).append(movie)
            weighted = [
                (user, movie, DECAY**i if i < RECENT_LIKES else 0.0)
                for user in liked
                for i, movie in enumerate(liked[user])
            ]

            movies = {user: [] for user in liked}
            if weighted:
                for r in rerank(spark, weighted, *current["tables"], args.k):
                    movies[r["userId"]].append({"movie_id": r["movieId"], "because": r["because"]})
            pipe = store.pipeline()
            for user in set(guests) - set(liked):  # the last like was removed
                pipe.delete(f"recs:user:{user}")
            for user in liked:
                pipe.set(f"recs:user:{user}", json.dumps(movies[user]), ex=KEEP_SECONDS)
            pipe.execute()
            conn.cursor().executemany(
                "UPDATE guests SET last_event = greatest(last_event, %s) WHERE guest_id = %s",
                [(e["ts"], e["user_id"]) for e in events],
            )
            # Everything is committed here, after Redis has the new list. The website stops
            # waiting when it sees the new last_event, so the list must be ready by then.

        delay = time.time() - min(e["ts"] for e in events) / 1000
        print(
            f"{len(likes)} like(s), {len(unlikes)} removed, {len(guests)} guest(s): "
            f"updated in {time.time() - start:.1f}s, {delay:.1f}s after the first event",
            flush=True,
        )

    return handle


def main():
    args = parse_args()
    store = redis.from_url(REDIS_URL, decode_responses=True)
    try:
        store.ping()
    except redis.RedisError as e:
        raise SystemExit(f"Cannot reach Redis: {e}\nTry: docker compose up -d")
    with psycopg.connect(args.db) as conn:
        create_likes_table(conn)
        create_guests_table(conn)
    topic_id = create_topic()

    # Spark downloads this Kafka connector the first time it runs
    connector = f"org.apache.spark:spark-sql-kafka-0-10_2.13:{pyspark.__version__}"
    spark = (
        SparkSession.builder.appName("RealTimeRecommendations")
        .master("local[4]")
        .config("spark.jars.packages", connector)
        .config("spark.driver.memory", args.memory)
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    print("Loading the batch results...", flush=True)
    handler = make_batch_handler(spark, store, args)
    stream = (
        parse_events(read_events(spark)).writeStream
        .foreachBatch(handler)
        .option("checkpointLocation", checkpoint_folder(args.out, topic_id))
        .start()
    )
    print("Ready. Like a movie on the website. Press Ctrl+C to stop.", flush=True)
    try:
        stream.awaitTermination()
    except KeyboardInterrupt:
        print("\nStopping...")
        stream.stop()
        spark.stop()


if __name__ == "__main__":
    main()
