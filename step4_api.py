"""
The API that the website calls (step 4, with live updates added in step 5).

Run step3_save_to_db.py first, then:
    pip install fastapi uvicorn psycopg-pool confluent-kafka redis
    uvicorn step4_api:app --reload

Then open http://localhost:8000/docs to try every endpoint in the browser.
"""

import json
import os
import re
import time
from collections import Counter
from contextlib import asynccontextmanager
from typing import Annotated

import redis
from confluent_kafka import KafkaException, Producer
from fastapi import FastAPI, HTTPException, Query
from fastapi import Path as PathParam
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from likes import create_dismissed_table, create_likes_table

VISITORS_FROM = 900_000  # user ids from here up are website visitors, not MovieLens users
ROW_SIZE = 12  # movies in a home page row
MIN_ROW = 5  # shorter rows are left out
DB = os.environ.get("DATABASE_URL", "dbname=video_recommender")
pool = ConnectionPool(DB, min_size=1, max_size=10, open=False, kwargs={"row_factory": dict_row})
store = redis.from_url(
    os.environ.get("REDIS_URL", "redis://localhost:6379"),
    decode_responses=True,
    socket_timeout=1,
    socket_connect_timeout=1,
)
producer = Producer(
    {
        "bootstrap.servers": os.environ.get("KAFKA_SERVERS", "localhost:9092"),
        "message.timeout.ms": 5000,
        "log_level": 0,
    }
)


@asynccontextmanager
async def lifespan(app):
    pool.open()
    with pool.connection() as conn:
        create_likes_table(conn)
        create_dismissed_table(conn)
    yield
    pool.close()


app = FastAPI(title="Video Recommendation API", lifespan=lifespan)

# Lets the Next.js site on port 3000 call this API from the browser
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)


def query(sql, params=()):
    with pool.connection() as conn:
        return conn.execute(sql, params).fetchall()


def tidy(row):
    """Turn 'Terminator, The (1984)' into title 'The Terminator' and year 1984."""
    title, year = row["title"].strip(), None
    if m := re.search(r"\s*\((\d{4})\)$", title):
        title, year = title[: m.start()], int(m.group(1))
    if m := re.fullmatch(r"(.+), (The|A|An)", title):
        title = f"{m.group(2)} {m.group(1)}"
    return {**row, "title": title, "year": year}


def get_popular(limit, hide=(), genre=None):
    rows = query(
        """SELECT p.rank, m.movie_id, m.title, m.genres, m.tmdb_id
           FROM popular_movies p JOIN movies m USING (movie_id)
           WHERE p.movie_id <> ALL(%s) AND (%s::text IS NULL OR %s = ANY(m.genres))
           ORDER BY p.rank LIMIT %s""",
        (list(hide), genre, genre, limit),
    )
    return [tidy(r) for r in rows]


def get_live(user_id):
    """Fresh recommendations from Redis. Empty if there are none."""
    try:
        saved = store.get(f"recs:user:{user_id}")
    except redis.RedisError:
        return []  # Redis is down, so use PostgreSQL instead
    live = json.loads(saved) if saved else []
    ids = [m["movie_id"] for m in live]
    reasons = [m["because"] for m in live if m["because"]]
    rows = query(
        "SELECT movie_id, title, genres, tmdb_id FROM movies WHERE movie_id = ANY(%s)",
        (ids + reasons,),
    )
    details = {r["movie_id"]: tidy(r) for r in rows}
    movies = []
    for m in live:
        if m["movie_id"] in details:
            because = details.get(m["because"])
            movies.append(
                {**details[m["movie_id"]], "because": because["title"] if because else None}
            )
    return movies


def get_saved(user_id):
    """The recommendations from the last training run."""
    rows = query(
        """SELECT m.movie_id, m.title, m.genres, m.tmdb_id
           FROM recommendations r JOIN movies m USING (movie_id)
           WHERE r.user_id = %s ORDER BY r.rank""",
        (user_id,),
    )
    return [tidy(r) for r in rows]


def movie_ids(table, user_id, order="movie_id"):
    sql = f"SELECT movie_id FROM {table} WHERE user_id = %s ORDER BY {order}"
    return [r["movie_id"] for r in query(sql, (user_id,))]


class Like(BaseModel):
    user_id: int = Field(ge=1, le=2_000_000_000)
    movie_id: int = Field(ge=1, le=2_000_000_000)


@app.post("/likes", status_code=202)
def like(body: Like):
    """Send a like to Kafka. Spark picks it up and updates the recommendations."""
    if not query("SELECT 1 FROM movies WHERE movie_id = %s", (body.movie_id,)):
        raise HTTPException(404, "Movie not found")
    event = {**body.model_dump(), "type": "like", "ts": int(time.time() * 1000)}
    outcome = []
    try:
        producer.produce(
            "events",
            key=str(body.user_id),
            value=json.dumps(event),
            on_delivery=lambda error, _: outcome.append(error),
        )
        producer.flush(6)
    except (KafkaException, BufferError) as e:
        outcome = [e]
    if not outcome or outcome[0] is not None:
        raise HTTPException(503, "Kafka is not running")
    with pool.connection() as conn:  # liking a movie cancels "Not interested"
        conn.execute(
            "DELETE FROM dismissed WHERE user_id = %s AND movie_id = %s",
            (body.user_id, body.movie_id),
        )
    return {"status": "sent"}


UserId = Annotated[int, PathParam(ge=1, le=2_000_000_000)]
MovieId = Annotated[int, PathParam(ge=1, le=2_000_000_000)]


@app.put("/users/{user_id}/dismissed/{movie_id}", status_code=204)
def dismiss(user_id: UserId, movie_id: MovieId):
    """Not interested. Only hides the movie, so it does not need Kafka or Spark."""
    if not query("SELECT 1 FROM movies WHERE movie_id = %s", (movie_id,)):
        raise HTTPException(404, "Movie not found")
    if query("SELECT 1 FROM likes WHERE user_id = %s AND movie_id = %s", (user_id, movie_id)):
        raise HTTPException(409, "The user likes this movie")
    with pool.connection() as conn:
        conn.execute(
            "INSERT INTO dismissed (user_id, movie_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (user_id, movie_id),
        )


@app.delete("/users/{user_id}/dismissed/{movie_id}", status_code=204)
def undo_dismiss(user_id: UserId, movie_id: MovieId):
    with pool.connection() as conn:
        conn.execute(
            "DELETE FROM dismissed WHERE user_id = %s AND movie_id = %s", (user_id, movie_id)
        )


@app.delete("/users/{user_id}/choices", status_code=204)
def reset_choices(user_id: UserId):
    """Forget what a user liked and dismissed, so the demo can start again."""
    try:
        store.delete(f"recs:user:{user_id}")
    except redis.RedisError:
        raise HTTPException(503, "Redis is not running")
    with pool.connection() as conn:
        conn.execute("DELETE FROM likes WHERE user_id = %s", (user_id,))
        conn.execute("DELETE FROM dismissed WHERE user_id = %s", (user_id,))
        if user_id >= VISITORS_FROM:  # a visitor without likes is a new user again
            conn.execute("DELETE FROM recommendations WHERE user_id = %s", (user_id,))
            conn.execute("DELETE FROM rated_movies WHERE user_id = %s", (user_id,))


@app.get("/users")
def users(limit: int = Query(20, ge=1, le=100)):
    """Some user ids to choose from in the demo."""
    rows = query(
        "SELECT DISTINCT user_id FROM recommendations ORDER BY user_id LIMIT %s", (limit,)
    )
    return [r["user_id"] for r in rows]


@app.get("/users/{user_id}/recommendations")
def recommendations(user_id: int, limit: int = Query(10, ge=1, le=50)):
    """Live results first, then the saved ones, then popular movies, until the list is full."""
    # Read the likes first. The stream saves a like only after its new list is in Redis.
    liked = movie_ids("likes", user_id, "liked_at DESC")
    dismissed = movie_ids("dismissed", user_id)
    hide = {*liked, *dismissed, *movie_ids("rated_movies", user_id)}
    movies, sources = [], []

    def fill(source, candidates):
        for movie in candidates:
            if len(movies) < limit and movie["movie_id"] not in hide:
                hide.add(movie["movie_id"])
                movies.append({**movie, "rank": len(movies) + 1})
                sources.append(source)

    fill("live", get_live(user_id))
    if len(movies) < limit:
        fill("als", get_saved(user_id))
    if len(movies) < limit:
        fill("popular", get_popular(limit, hide))
    return {
        "user_id": user_id,
        "source": sources[0] if sources else "popular",
        "movies": movies,
        "liked": liked,
        "dismissed": dismissed,
    }


@app.get("/users/{user_id}/rows")
def home_rows(user_id: int):
    """The rows under the top picks. No movie is repeated, rated, liked or dismissed."""
    picks = recommendations(user_id, limit=10)
    hide = {*movie_ids("rated_movies", user_id), *picks["liked"], *picks["dismissed"]}
    hide |= {m["movie_id"] for m in picks["movies"]}
    rows = []

    def add(row_id, title, movies):
        movies = [m for m in movies if m["movie_id"] not in hide][:ROW_SIZE]
        if len(movies) >= MIN_ROW:
            rows.append({"id": row_id, "title": title, "movies": movies})
            hide.update(m["movie_id"] for m in movies)

    for movie_id in picks["liked"][:2]:  # the newest likes come first
        try:
            found = similar(movie_id, limit=20)
        except HTTPException:
            continue  # the movie is no longer in the data
        add(f"liked-{movie_id}", f"Because you liked {found['movie']['title']}", found["similar"])

    if picks["source"] != "popular":  # otherwise the top picks are already the popular movies
        add("popular", "Popular with everyone", get_popular(ROW_SIZE, hide))

    # IMAX is a screen format, not a genre
    genres = Counter(g for m in picks["movies"] for g in m["genres"] if g != "IMAX")
    for genre, _ in genres.most_common(2):
        add(f"genre-{genre}", f"Popular in {genre}", get_popular(ROW_SIZE, hide, genre))
    return rows


@app.get("/popular")
def popular(limit: int = Query(10, ge=1, le=100)):
    """The most rated movies."""
    return get_popular(limit)


@app.get("/movies")
def search(q: str = Query(min_length=2), limit: int = Query(10, ge=1, le=50)):
    """Search movies by title."""
    rows = query(
        """SELECT movie_id, title, genres, tmdb_id FROM movies
           WHERE strpos(lower(title), lower(%s)) > 0 ORDER BY title LIMIT %s""",
        (q, limit),
    )
    return [tidy(r) for r in rows]


@app.get("/movies/{movie_id}/similar")
def similar(movie_id: int, limit: int = Query(10, ge=1, le=20)):
    """Movies liked by similar people. Empty if the movie has too few ratings."""
    movie = query(
        "SELECT movie_id, title, genres, tmdb_id FROM movies WHERE movie_id = %s", (movie_id,)
    )
    if not movie:
        raise HTTPException(404, "Movie not found")
    rows = query(
        """SELECT s.rank, m.movie_id, m.title, m.genres, m.tmdb_id, s.similarity
           FROM similar_movies s JOIN movies m ON m.movie_id = s.similar_movie_id
           WHERE s.movie_id = %s ORDER BY s.rank LIMIT %s""",
        (movie_id, limit),
    )
    return {"movie": tidy(movie[0]), "similar": [tidy(r) for r in rows]}
