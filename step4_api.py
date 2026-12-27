"""
The API that the website calls (step 4, with live updates added in step 5).

Run step3_save_to_db.py first, then:
    pip install fastapi uvicorn psycopg-pool confluent-kafka redis
    uvicorn step4_api:app --reload

Then open http://localhost:8000/docs to see every endpoint. The ones that change
something only accept requests from the website.

Everything under /me is about the guest whose secret code is in the cookie. The browser
never sends a user id, so there is none to change.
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
from fastapi import APIRouter, Cookie, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi import Path as PathParam
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from guests import (
    KEEP_DAYS,
    create_guest,
    create_guests_table,
    delete_guests,
    find_guest,
    lock_guests,
)
from likes import create_dismissed_table, create_likes_table

COOKIE = "__Host-guest"  # browsers only accept this name for a secure cookie of this one site
# The addresses of the website. Other sites may not change anything for a guest
SITES = os.environ.get("SITE_URLS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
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
        create_guests_table(conn)
    yield
    pool.close()


app = FastAPI(title="Video Recommendation API", lifespan=lifespan)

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


def get_top_rated(limit, hide=()):
    """The best weighted average, so a few high ratings are not enough to be on top."""
    rows = query(
        """SELECT m.movie_id, m.title, m.genres, m.tmdb_id
           FROM popular_movies p JOIN movies m USING (movie_id)
           WHERE p.movie_id <> ALL(%s) ORDER BY p.avg_rating DESC, p.rank LIMIT %s""",
        (list(hide), limit),
    )
    return [tidy(r) for r in rows]


def get_live(user_id):
    """Fresh recommendations from Redis, or None if Spark has not made a list."""
    try:
        saved = store.get(f"recs:user:{user_id}")
    except redis.RedisError:
        return []  # Redis is down, so use PostgreSQL instead
    if saved is None:
        return None
    live = json.loads(saved)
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


def now_ms():
    return int(time.time() * 1000)


def send(event_type, guest, ts, **data):
    """Put an event in the queue for Kafka. Returns a list that will hold the outcome."""
    event = {"user_id": guest, "type": event_type, "ts": ts, **data}
    outcome = []
    try:
        producer.produce(
            "events",
            key=str(guest),
            value=json.dumps(event),
            on_delivery=lambda error, _: outcome.append(error),
        )
    except (KafkaException, BufferError) as e:
        outcome.append(e)
    return outcome


def send_and_wait(event_type, guest, ts, **data):
    """Returns True once Kafka has the event."""
    outcome = send(event_type, guest, ts, **data)
    producer.flush(6)
    if not outcome or outcome[0] is not None:
        return False
    try:
        store.set(f"sent:{guest}", ts, ex=60)  # so that a reloaded page also waits for Spark
    except redis.RedisError:
        pass
    return True


def is_waiting(guest, last_event):
    """Whether Spark is still working on a change from the last minute."""
    try:
        return int(store.get(f"sent:{guest}") or 0) > last_event
    except redis.RedisError:
        return False


def ask_for_list(guest):
    """The guest's list has expired, so Spark makes a new one. Asks at most twice a minute."""
    try:
        if store.set(f"refresh:{guest}", 1, nx=True, ex=30):
            send("refresh", guest, now_ms())
            producer.poll(0)
        return True
    except redis.RedisError:
        return False


def check_site(request: Request, response: Response):
    """Another website can make a browser send the cookie, but it can't fake the Origin."""
    if request.method != "GET" and request.headers.get("origin") not in SITES:
        raise HTTPException(403, "This request did not come from the website")
    response.headers["Cache-Control"] = "no-store"


def set_cookie(response, code):
    response.set_cookie(
        COOKIE, code, max_age=KEEP_DAYS * 24 * 3600, secure=True, httponly=True, samesite="lax"
    )


def current_guest(response: Response, code: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    """The guest that the cookie belongs to, or None. A wrong code counts as no guest."""
    if not code:
        return None
    with pool.connection() as conn:
        guest, new_visit = find_guest(conn, code)
    if new_visit:
        set_cookie(response, code)  # so that the 90 days start again
    return guest


Guest = Annotated[int | None, Depends(current_guest)]
MovieId = Annotated[int, PathParam(ge=1, le=2_000_000_000)]
me = APIRouter(prefix="/me", dependencies=[Depends(check_site)])


class Like(BaseModel):
    movie_id: int = Field(ge=1, le=2_000_000_000)
    liked_at: int | None = Field(default=None, ge=0)  # Undo sends the time of the old like


def check_movie(movie_id):
    if not query("SELECT 1 FROM movies WHERE movie_id = %s", (movie_id,)):
        raise HTTPException(404, "Movie not found")


@me.post("/likes", status_code=202)
def like(body: Like, response: Response, guest: Guest):
    """Send a like to Kafka. Spark picks it up and updates the recommendations."""
    check_movie(body.movie_id)
    code = None
    if guest is None:  # Spark only accepts likes from guests that exist
        with pool.connection() as conn:
            guest, code = create_guest(conn)
    ts = now_ms()
    liked_at = ts if body.liked_at is None else min(body.liked_at, ts)
    if not send_and_wait("like", guest, ts, movie_id=body.movie_id, liked_at=liked_at):
        if code:
            with pool.connection() as conn:
                delete_guests(conn, [guest])
        raise HTTPException(503, "Kafka is not running")
    with pool.connection() as conn:  # liking a movie cancels "Not interested"
        conn.execute(
            "DELETE FROM dismissed WHERE user_id = %s AND movie_id = %s", (guest, body.movie_id)
        )
    if code:
        set_cookie(response, code)
    return {"ts": ts, "liked_at": liked_at}


@me.get("/likes")
def my_likes(guest: Guest):
    """The movies that the guest likes, newest first."""
    rows = query(
        """SELECT m.movie_id, m.title, m.genres, m.tmdb_id,
                  round(extract(epoch FROM l.liked_at) * 1000)::bigint AS liked_at
           FROM likes l JOIN movies m USING (movie_id)
           WHERE l.user_id = %s ORDER BY l.liked_at DESC""",
        (guest,),
    )
    return [tidy(r) for r in rows]


@me.delete("/likes/{movie_id}", status_code=202)
def unlike(movie_id: MovieId, guest: Guest):
    """
    Remove a like. This goes through Kafka too, so that it can't overtake a like that
    Spark has not saved yet. Returns when the movie was liked, which Undo needs.
    """
    if guest is None:
        raise HTTPException(404, "There are no likes")
    old = query(
        """SELECT round(extract(epoch FROM liked_at) * 1000)::bigint AS liked_at
           FROM likes WHERE user_id = %s AND movie_id = %s""",
        (guest, movie_id),
    )
    ts = now_ms()
    if not send_and_wait("unlike", guest, ts, movie_id=movie_id):
        raise HTTPException(503, "Kafka is not running")
    return {"ts": ts, "liked_at": old[0]["liked_at"] if old else None}


@me.put("/dismissed/{movie_id}", status_code=204)
def dismiss(movie_id: MovieId, response: Response, guest: Guest):
    """Not interested. Only hides the movie, so it does not need Kafka or Spark."""
    check_movie(movie_id)
    if guest and query(
        "SELECT 1 FROM likes WHERE user_id = %s AND movie_id = %s", (guest, movie_id)
    ):
        raise HTTPException(409, "The guest likes this movie")
    code = None
    with pool.connection() as conn:
        if guest is None:
            guest, code = create_guest(conn)
        elif not lock_guests(conn, [guest]):
            raise HTTPException(409, "The guest was just deleted")
        conn.execute(
            "INSERT INTO dismissed (user_id, movie_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (guest, movie_id),
        )
    if code:
        set_cookie(response, code)


@me.delete("/dismissed/{movie_id}", status_code=204)
def undo_dismiss(movie_id: MovieId, guest: Guest):
    with pool.connection() as conn:
        conn.execute(
            "DELETE FROM dismissed WHERE user_id = %s AND movie_id = %s", (guest, movie_id)
        )


@me.delete("", status_code=204)
def delete_my_data(response: Response, guest: Guest):
    """Forget the guest and all their choices. The next like starts a new guest."""
    if guest is not None:
        try:
            with pool.connection() as conn:
                delete_guests(conn, [guest])
                # Before the commit, so either everything is deleted or nothing is
                store.delete(f"recs:user:{guest}", f"refresh:{guest}", f"sent:{guest}")
        except redis.RedisError:
            raise HTTPException(503, "Redis is not running")
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")


def get_recommendations(guest, limit=10):
    """
    Guests with likes get the live list first, then the saved one, then popular movies,
    until the list is full. Everybody else gets the top rated movies.
    """
    # Read these in this order. The stream commits the likes and last_event together, after
    # the new list is in Redis, so the likes and the list are at least as new as last_event.
    found = query("SELECT last_event FROM guests WHERE guest_id = %s", (guest,))
    liked = movie_ids("likes", guest, "liked_at DESC")
    dismissed = movie_ids("dismissed", guest)
    hide = {*liked, *dismissed, *movie_ids("rated_movies", guest)}
    movies, sources = [], []

    def fill(source, candidates):
        for movie in candidates:
            if len(movies) < limit and movie["movie_id"] not in hide:
                hide.add(movie["movie_id"])
                movies.append({**movie, "rank": len(movies) + 1})
                sources.append(source)

    last_event = found[0]["last_event"] if found else 0
    refreshing = bool(found) and is_waiting(guest, last_event)
    if liked:
        live = get_live(guest)
        fill("live", live or [])
        if len(movies) < limit:
            saved = get_saved(guest)
            if live is None and not saved:
                refreshing = ask_for_list(guest) or refreshing
            fill("als", saved)
        if len(movies) < limit:
            fill("popular", get_popular(limit, hide))
    else:
        fill("top_rated", get_top_rated(limit, hide))
    return {
        "source": sources[0] if sources else "popular",
        "movies": movies,
        "liked": liked,
        "dismissed": dismissed,
        "last_event": last_event,
        "refreshing": refreshing,  # Spark is still working on the list
    }


@me.get("/recommendations")
def recommendations(guest: Guest, limit: int = Query(10, ge=1, le=50)):
    return {"guest": guest is not None, **get_recommendations(guest, limit)}


@me.get("/rows")
def home_rows(guest: Guest):
    """The rows under the top picks. No movie is repeated, rated, liked or dismissed."""
    picks = get_recommendations(guest)
    hide = {*movie_ids("rated_movies", guest), *picks["liked"], *picks["dismissed"]}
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


app.include_router(me)
