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
A "picks" event has several likes and removals from the "choose movies" page. They are
saved and ranked together, so the page updates once.
A "refresh" event only makes the list again. It is sent when a guest has likes but no
list, and after a retrain.

Spark reads the events, and keeps its place in Kafka if this program stops. The ranking
is plain Python: one guest's list is a few hundred sums, which takes less than a
millisecond, while starting a Spark job for it takes about a second.
"""

import argparse
import json
import os
import time
from collections import defaultdict
from pathlib import Path

import psycopg
import pyspark
import redis
from confluent_kafka import TopicCollection
from confluent_kafka.admin import AdminClient, NewTopic
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from guests import create_guests_table, lock_guests
from likes import create_likes_table
from step2_als import LIVE, MODELS

KAFKA = os.environ.get("KAFKA_SERVERS", "localhost:9092")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
TOPIC = "events"
EVENT_SCHEMA = (
    "user_id INT, movie_id INT, type STRING, ts LONG, liked_at LONG, "
    "liked ARRAY<INT>, removed ARRAY<INT>"
)

RECENT_LIKES = 20  # how many of the latest likes affect the result
DECAY = 0.85  # each older like counts 15% less than the one after it
ALS_MOVIES = 10  # how many of the saved ALS recommendations are scored
ALS_WEIGHT = MODELS[LIVE]["live_weight"]  # how much their scores count
KEEP_SECONDS = 7 * 24 * 3600


def parse_args():
    p = argparse.ArgumentParser(description="Real-time recommendations")
    p.add_argument("--out", default="output", help="folder for the place in Kafka")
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
        # Kafka holds back an answer for up to 500 ms, hoping for more messages
        .option("kafka.fetch.max.wait.ms", "20")
        .load()
    )


def parse_events(events):
    return (
        events.select(
            F.from_json(F.col("value").cast("string"), EVENT_SCHEMA).alias("e"), "offset"
        )
        .select("e.*", "offset")
        .filter("user_id IS NOT NULL AND ts IS NOT NULL")
        .filter(
            "type IN ('refresh', 'picks') OR (type IN ('like', 'unlike') AND movie_id IS NOT NULL)"
        )
    )


def clicks(events):
    """One (guest, movie, time of the like) per click. The time is None for a removal."""
    for e in events:
        guest = e["user_id"]
        if e["type"] == "like":
            yield guest, e["movie_id"], e["liked_at"] or e["ts"]
        elif e["type"] == "unlike":
            yield guest, e["movie_id"], None
        elif e["type"] == "picks":
            for movie in e["removed"] or []:
                yield guest, movie, None
            liked = e["liked"] or []
            for i, movie in enumerate(liked):  # the last pick is the newest like
                yield guest, movie, e["ts"] - (len(liked) - 1 - i)


def load_ranking_data(conn, liked):
    """What the ranking needs for these guests, from the last training run."""
    guests = list(liked)
    recent = {movie for movies in liked.values() for movie in movies[:RECENT_LIKES]}
    als, similar, rated = defaultdict(list), defaultdict(list), defaultdict(set)
    # float8 keeps the exact score. Without it, PostgreSQL sends a rounded one
    for guest, movie, score in conn.execute(
        """SELECT user_id, movie_id, score::float8 FROM recommendations
           WHERE user_id = ANY(%s) AND rank <= %s""",
        (guests, ALS_MOVIES),
    ):
        als[guest].append((movie, ALS_WEIGHT * score))
    for movie, other, similarity in conn.execute(
        """SELECT movie_id, similar_movie_id, similarity FROM similar_movies
           WHERE movie_id = ANY(%s)""",
        (list(recent),),
    ):
        similar[movie].append((other, similarity))
    for guest, movie in conn.execute(
        "SELECT user_id, movie_id FROM rated_movies WHERE user_id = ANY(%s)", (guests,)
    ):
        rated[guest].add(movie)
    return als, similar, rated


def rank(liked, als, similar, rated, k):
    """
    One guest's list, best first. `liked` has the newest like first. Each movie comes
    with the like that added most to its score, or None if only ALS suggested it.
    """
    scores = defaultdict(float, als)
    because = {}
    for i, like in enumerate(liked[:RECENT_LIKES]):
        for movie, similarity in similar.get(like, ()):
            added = DECAY**i * similarity
            scores[movie] += added
            if movie not in because or added > because[movie][0]:
                because[movie] = (added, like)
    hidden = rated.union(liked)
    best = sorted((-score, movie) for movie, score in scores.items() if movie not in hidden)
    return [
        {"movie_id": movie, "because": because[movie][1] if movie in because else None}
        for _, movie in best[:k]
    ]


def make_batch_handler(store, args):
    def handle(batch, batch_id):
        # A guest's events share a partition, so the offset gives their order
        events = sorted(batch.collect(), key=lambda e: e["offset"])
        if not events:
            return
        start = time.time()

        with psycopg.connect(args.db) as conn:
            # Deleting a guest waits until this is saved, and then removes it too
            guests = lock_guests(conn, {e["user_id"] for e in events})
            events = [e for e in events if e["user_id"] in guests]
            if not events:
                return
            # Only the last click on each movie counts
            changes = {(guest, movie): liked_at for guest, movie, liked_at in clicks(events)}
            likes = [(*key, liked_at) for key, liked_at in changes.items() if liked_at is not None]
            unlikes = [key for key, liked_at in changes.items() if liked_at is None]
            conn.cursor().executemany(
                "DELETE FROM likes WHERE user_id = %s AND movie_id = %s",
                unlikes,
            )
            # Saving the same like twice changes nothing, so a retry is safe
            conn.cursor().executemany(
                """INSERT INTO likes VALUES (%s, %s, to_timestamp(%s / 1000.0))
                   ON CONFLICT (user_id, movie_id) DO UPDATE SET liked_at = excluded.liked_at""",
                likes,
            )
            liked = {}
            for user, movie in conn.execute(
                "SELECT user_id, movie_id FROM likes WHERE user_id = ANY(%s) ORDER BY liked_at DESC",
                (guests,),
            ):
                liked.setdefault(user, []).append(movie)
            als, similar, rated = load_ranking_data(conn, liked)
            pipe = store.pipeline()
            for user in set(guests) - set(liked):  # the last like was removed
                pipe.delete(f"recs:user:{user}")
            for user in liked:
                movies = rank(liked[user], als[user], similar, rated[user], args.k)
                pipe.set(f"recs:user:{user}", json.dumps(movies), ex=KEEP_SECONDS)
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
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    handler = make_batch_handler(store, args)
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
