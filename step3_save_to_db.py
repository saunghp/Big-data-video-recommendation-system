"""
Step 3: save the batch results to PostgreSQL.

Run step1_baseline.py and step2_als.py first, then:
    pip install "psycopg[binary]"
    python step3_save_to_db.py

Tables it fills:
    movies           title, genres and TMDB id (for posters later)
    recommendations  each user's top movies from ALS
    similar_movies   closest movies to each movie, used by the real-time step
    popular_movies   most rated movies, shown to new users with no history
    rated_movies     what each user has rated, so the website can hide it

It is safe to run again after retraining. Everything is replaced in one
transaction, so the website never sees half-updated results.
"""

import argparse
from pathlib import Path

import numpy as np
import psycopg
from pyspark.ml.recommendation import ALSModel
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from step1_baseline import MOVIES_SCHEMA, movie_stats
from step2_als import LIVE, MODELS

LINKS_SCHEMA = "movieId INT, imdbId STRING, tmdbId INT"

TABLES = """
CREATE TABLE IF NOT EXISTS movies (
    movie_id INTEGER PRIMARY KEY,
    title    TEXT NOT NULL,
    genres   TEXT[] NOT NULL,
    tmdb_id  INTEGER
);
CREATE TABLE IF NOT EXISTS recommendations (
    user_id  INTEGER NOT NULL,
    rank     INTEGER NOT NULL,
    movie_id INTEGER NOT NULL REFERENCES movies,
    score    REAL NOT NULL,
    PRIMARY KEY (user_id, rank)
);
CREATE TABLE IF NOT EXISTS similar_movies (
    movie_id         INTEGER NOT NULL REFERENCES movies,
    rank             INTEGER NOT NULL,
    similar_movie_id INTEGER NOT NULL REFERENCES movies,
    similarity       REAL NOT NULL,
    PRIMARY KEY (movie_id, rank)
);
CREATE TABLE IF NOT EXISTS popular_movies (
    rank        INTEGER PRIMARY KEY,
    movie_id    INTEGER NOT NULL REFERENCES movies,
    num_ratings INTEGER NOT NULL,
    avg_rating  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rated_movies (
    user_id  INTEGER NOT NULL,
    movie_id INTEGER NOT NULL REFERENCES movies,
    PRIMARY KEY (user_id, movie_id)
);
"""

POPULAR_MIN_RATINGS = 20  # enough movies for a row in most genres


def parse_args():
    p = argparse.ArgumentParser(description="Save recommendations to PostgreSQL")
    p.add_argument("--data", default="data/ml-latest-small", help="unzipped MovieLens folder")
    p.add_argument("--out", default="output", help="folder that steps 1 and 2 saved to")
    p.add_argument("--db", default="dbname=video_recommender", help="PostgreSQL connection")
    p.add_argument("--similar", type=int, default=20, help="similar movies to keep per movie")
    p.add_argument("--min-ratings", type=int, default=5,
                   help="skip similarity for movies with fewer ratings (too little evidence)")
    p.add_argument("--memory", default="4g", help="Spark driver memory")
    return p.parse_args()


def similar_movies(model, train, top, min_ratings):
    """
    Cosine similarity between the movie factors that ALS learned. A movie gets a list if it
    has `min_ratings` ratings of any kind. Only movies with that many ratings that the model
    learned from can be in a list, because the factors of the others are less reliable.
    """
    counts = train.groupBy("movieId").agg(
        F.count("*").alias("ratings"),
        F.sum((F.col("rating") >= MODELS[LIVE]["min_rating"]).cast("int")).alias("learned"),
    )
    items = (
        model.itemFactors.withColumnRenamed("id", "movieId")
        .join(counts.filter(F.col("ratings") >= min_ratings), "movieId")
        .select("movieId", "features", "learned").orderBy("movieId").collect()
    )
    ids = np.array([r["movieId"] for r in items])
    vectors = np.array([r["features"] for r in items], dtype=np.float32)
    lengths = np.linalg.norm(vectors, axis=1)
    reliable = np.array([r["learned"] >= min_ratings for r in items])[lengths > 0]
    ids, vectors = ids[lengths > 0], vectors[lengths > 0]
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)

    # Work in blocks so the big dataset does not fill the memory
    for start in range(0, len(ids), 1000):
        block = vectors[start:start + 1000] @ vectors.T
        for row, scores in enumerate(block):
            scores[start + row] = -np.inf  # a movie is not similar to itself
            scores[~reliable] = -np.inf
            best = [i for i in np.argsort(-scores)[:top] if np.isfinite(scores[i])]
            for rank, i in enumerate(best, start=1):
                yield int(ids[start + row]), rank, int(ids[i]), float(scores[i])


def copy_rows(cur, table, columns, rows):
    count = 0
    with cur.copy(f"COPY {table} ({columns}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)
            count += 1
    print(f"{table:16}{count:>10,} rows")


def show_example(cur):
    cur.execute("SELECT min(user_id) FROM recommendations")
    user = cur.fetchone()[0]
    cur.execute(
        """SELECT r.rank, m.title FROM recommendations r JOIN movies m USING (movie_id)
           WHERE r.user_id = %s ORDER BY r.rank LIMIT 5""",
        (user,),
    )
    print(f"\nTop 5 for user {user}, read back from PostgreSQL")
    for rank, title in cur:
        print(f"  {rank}. {title}")

    cur.execute(
        """SELECT s.movie_id, m.title FROM popular_movies p
           JOIN similar_movies s USING (movie_id) JOIN movies m USING (movie_id)
           ORDER BY p.rank LIMIT 1"""
    )
    movie = cur.fetchone()
    if movie:
        cur.execute(
            """SELECT s.rank, m.title FROM similar_movies s
               JOIN movies m ON m.movie_id = s.similar_movie_id
               WHERE s.movie_id = %s ORDER BY s.rank LIMIT 5""",
            (movie[0],),
        )
        print(f"\nMost similar to {movie[1]}")
        for rank, title in cur:
            print(f"  {rank}. {title}")


def main():
    args = parse_args()
    data, out = Path(args.data), Path(args.out)
    if not (out / "recommendations").exists():
        raise SystemExit("Run step2_als.py first. It creates the recommendations.")

    # Check the database before starting Spark, so problems show up quickly
    try:
        conn = psycopg.connect(args.db)
    except psycopg.OperationalError as e:
        raise SystemExit(
            f"Cannot connect to PostgreSQL: {e}\nTry: sudo service postgresql start"
        )

    spark = (
        SparkSession.builder.appName("SaveToPostgres")
        .master("local[*]")
        .config("spark.driver.memory", args.memory)
        .config("spark.sql.shuffle.partitions", "16")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")

    movies = spark.read.csv(
        str(data / "movies.csv"), header=True, schema=MOVIES_SCHEMA, escape='"'
    )
    links = spark.read.csv(str(data / "links.csv"), header=True, schema=LINKS_SCHEMA)
    movies = (
        movies.join(links, "movieId", "left")
        .withColumn("genres", F.expr("filter(split(genres, '[|]'), g -> g != '(no genres listed)')"))
        .select("movieId", "title", "genres", "tmdbId")
    )
    recs = spark.read.parquet(str(out / "recommendations")).select(
        "userId", "rank", "movieId", "score"
    )
    train = spark.read.parquet(str(out / "train"))
    stats, _ = movie_stats(train)
    stats.cache()
    popular = (
        stats.filter(F.col("num_ratings") >= POPULAR_MIN_RATINGS)
        .orderBy(F.desc("num_ratings"), "movieId").collect()
    )
    model = ALSModel.load(str(out / "als_implicit"))

    # Prepare everything first, so the tables are only locked for a moment
    movie_rows = [tuple(r) for r in movies.collect()]
    rec_rows = [tuple(r) for r in recs.collect()]
    rated_rows = [tuple(r) for r in train.select("userId", "movieId").distinct().collect()]
    similar_rows = list(similar_movies(model, train, args.similar, args.min_ratings))

    print("\n=== Saving to PostgreSQL ===")
    with conn, conn.cursor() as cur:
        cur.execute(TABLES)
        cur.execute(
            "TRUNCATE movies, recommendations, similar_movies, popular_movies, rated_movies"
        )
        copy_rows(cur, "movies", "movie_id, title, genres, tmdb_id", movie_rows)
        copy_rows(cur, "recommendations", "user_id, rank, movie_id, score", rec_rows)
        copy_rows(cur, "similar_movies", "movie_id, rank, similar_movie_id, similarity",
                  similar_rows)
        copy_rows(cur, "popular_movies", "rank, movie_id, num_ratings, avg_rating",
                  ((i, r["movieId"], r["num_ratings"], r["score"])
                   for i, r in enumerate(popular, start=1)))
        copy_rows(cur, "rated_movies", "user_id, movie_id", rated_rows)
        show_example(cur)
    print("\nDone. Everything is saved in the video_recommender database.")
    spark.stop()


if __name__ == "__main__":
    main()
