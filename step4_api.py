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
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, BeforeValidator, Field

import limits
from guests import (
    KEEP_DAYS,
    create_guest,
    create_guests_table,
    delete_guests,
    delete_old_guests,
    find_guest,
    lock_guests,
)
from likes import create_dismissed_table, create_likes_table
from starters import KNOWN, MOODS, PROFILES, fits, starters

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
        # The retrain does this too, but it only runs if the computer is on at that time
        delete_old_guests(conn)
    yield
    pool.close()


app = FastAPI(title="Video Recommendation API", lifespan=lifespan)


@app.middleware("http")
async def limit_requests(request: Request, call_next):
    limits.new_guests.forget_old()  # so that addresses are forgotten on time
    who = limits.visitor(request)
    limiter = limits.page_requests if request.url.path == "/allow" else limits.api_requests
    if who and not limiter.allow(who):
        return JSONResponse(
            {"detail": "Too many requests"}, 429, {"Retry-After": "60", "Cache-Control": "no-store"}
        )
    return await call_next(request)


@app.get("/allow", status_code=204, include_in_schema=False)
def allow():
    """Caddy asks this before it sends a visitor to a page, so that pages are limited too."""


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


def get_top_rated(limit, hide=(), mood=None):
    """The best weighted average, so a few high ratings are not enough to be on top."""
    _, _, wanted, unwanted = MOODS[mood] if mood else (None,) * 4
    rows = query(
        """SELECT m.movie_id, m.title, m.genres, m.tmdb_id
           FROM popular_movies p JOIN movies m USING (movie_id)
           WHERE p.movie_id <> ALL(%s)
             AND (%s::text[] IS NULL OR (m.genres && %s::text[] AND NOT m.genres && %s::text[]))
           ORDER BY p.avg_rating DESC, p.rank LIMIT %s""",
        (list(hide), wanted, wanted, unwanted, limit),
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
# Any other word counts as no mood, so a mood from an old tab can't break the page
Mood = Annotated[str | None, BeforeValidator(lambda mood: mood if mood in MOODS else None)]
Id = Annotated[int, Field(ge=1, le=2_000_000_000)]
me = APIRouter(prefix="/me", dependencies=[Depends(check_site)])


class Like(BaseModel):
    movie_id: Id
    liked_at: int | None = Field(default=None, ge=0)  # Undo sends the time of the old like


class Picks(BaseModel):
    liked: list[Id] = Field(max_length=1000)  # the last one counts as the newest like
    removed: list[Id] = Field(max_length=1000)


def check_movie(movie_id):
    if not query("SELECT 1 FROM movies WHERE movie_id = %s", (movie_id,)):
        raise HTTPException(404, "Movie not found")


def new_guest(conn, request):
    if not limits.may_create_guest(request):
        raise HTTPException(429, "Too many new guests")
    return create_guest(conn)


def send_likes(request, response, guest, movies, event_type, ts, **data):
    """Send an event that likes these movies. The first one creates the guest."""
    code = None
    if guest is None:  # Spark only accepts likes from guests that exist
        with pool.connection() as conn:
            guest, code = new_guest(conn, request)
    if not send_and_wait(event_type, guest, ts, **data):
        if code:
            with pool.connection() as conn:
                delete_guests(conn, [guest])
        raise HTTPException(503, "Kafka is not running")
    with pool.connection() as conn:  # liking a movie cancels "Not interested"
        conn.execute(
            "DELETE FROM dismissed WHERE user_id = %s AND movie_id = ANY(%s)", (guest, movies)
        )
    if code:
        set_cookie(response, code)


@me.post("/likes", status_code=202)
def like(body: Like, request: Request, response: Response, guest: Guest):
    """Send a like to Kafka. Spark picks it up and updates the recommendations."""
    check_movie(body.movie_id)
    ts = now_ms()
    liked_at = ts if body.liked_at is None else min(body.liked_at, ts)
    data = {"movie_id": body.movie_id, "liked_at": liked_at}
    send_likes(request, response, guest, [body.movie_id], "like", ts, **data)
    return {"ts": ts, "liked_at": liked_at}


@me.post("/picks", status_code=202)
def save_picks(body: Picks, request: Request, response: Response, guest: Guest):
    """Several likes and removals as one event, so that the page updates once."""
    liked = list(dict.fromkeys(body.liked))
    removed = [m for m in dict.fromkeys(body.removed) if m not in liked]
    if not liked and (guest is None or not removed):
        raise HTTPException(422, "There is nothing to save")
    known = query("SELECT count(*) AS n FROM movies WHERE movie_id = ANY(%s)", (liked,))
    if known[0]["n"] != len(liked):
        raise HTTPException(404, "Movie not found")
    ts = now_ms()
    send_likes(request, response, guest, liked, "picks", ts, liked=liked, removed=removed)
    return {"ts": ts}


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
def dismiss(movie_id: MovieId, request: Request, response: Response, guest: Guest):
    """Not interested. Only hides the movie, so it does not need Kafka or Spark."""
    check_movie(movie_id)
    if guest and query(
        "SELECT 1 FROM likes WHERE user_id = %s AND movie_id = %s", (guest, movie_id)
    ):
        raise HTTPException(409, "The guest likes this movie")
    code = None
    with pool.connection() as conn:
        if guest is None:
            guest, code = new_guest(conn, request)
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


def get_recommendations(guest, limit=10, mood=None):
    """
    Guests with likes get the live list first, then the saved one, until the list is full.
    Gaps are filled with top rated movies: first from the mood, if there is one, and then
    from all movies. Everybody else gets the top rated movies.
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
            if mood:
                fill("mood", get_top_rated(limit, hide, mood))
            fill("top_rated", get_top_rated(limit, hide))
    else:
        fill("top_rated", get_top_rated(limit, hide))
    return {
        "source": sources[0] if sources else "top_rated",
        "movies": movies,
        "liked": liked,
        "dismissed": dismissed,
        "last_event": last_event,
        "refreshing": refreshing,  # Spark is still working on the list
    }


@me.get("/recommendations")
def recommendations(guest: Guest, mood: Mood = None, limit: int = Query(10, ge=1, le=50)):
    return {"guest": guest is not None, **get_recommendations(guest, limit, mood)}


@me.get("/rows")
def home_rows(guest: Guest, mood: Mood = None):
    """The rows around the top picks. No movie is repeated, rated, liked or dismissed."""
    picks = get_recommendations(guest, 50, mood)
    ranked, picks["movies"] = picks["movies"], picks["movies"][:10]
    hide = {*movie_ids("rated_movies", guest), *picks["liked"], *picks["dismissed"]}
    hide |= {m["movie_id"] for m in picks["movies"]}
    rows = []

    def add(row_id, title, movies):
        movies = [m for m in movies if m["movie_id"] not in hide][:ROW_SIZE]
        if len(movies) >= MIN_ROW:
            rows.append({"id": row_id, "title": title, "movies": movies})
            hide.update(m["movie_id"] for m in movies)

    if mood:  # the guest's own ranking after the top picks, and then the top rated ones
        best = {m["movie_id"]: m for m in ranked if fits(mood, m["genres"])}
        more = get_top_rated(ROW_SIZE, {*hide, *best}, mood)
        add("mood", MOODS[mood][1], [*best.values(), *more])

    for movie_id in picks["liked"][:2]:  # the newest likes come first
        try:
            found = similar(movie_id, limit=20)
        except HTTPException:
            continue  # the movie is no longer in the data
        add(f"liked-{movie_id}", f"Because you liked {found['movie']['title']}", found["similar"])

    add("popular", "Popular with everyone", get_popular(ROW_SIZE, hide))

    # IMAX is a screen format, not a genre
    genres = Counter(g for m in picks["movies"] for g in m["genres"] if g != "IMAX")
    for genre, _ in genres.most_common(2):
        add(f"genre-{genre}", f"Popular in {genre}", get_popular(ROW_SIZE, hide, genre))
    return rows


@app.get("/moods")
def moods():
    return [{"key": key, "name": name} for key, (name, *_) in MOODS.items()]


@app.get("/starters")
def starter_movies(mood: Mood = None):
    """Well-known movies from different genres and periods, for new visitors to pick from."""
    rows = query(
        """SELECT m.movie_id, m.title, m.genres, m.tmdb_id
           FROM popular_movies p JOIN movies m USING (movie_id)
           WHERE p.num_ratings >= %s ORDER BY p.rank""",
        (KNOWN,),
    )
    return starters([tidy(r) for r in rows], mood)


@app.get("/top-rated")
def top_rated(mood: Mood = None, limit: int = Query(10, ge=1, le=50)):
    """Shown when Spark takes too long."""
    movies = get_top_rated(limit, mood=mood)
    if len(movies) < limit:
        movies += get_top_rated(limit - len(movies), [m["movie_id"] for m in movies])
    return movies


@app.get("/demo/{name}")
def demo_profile(name: str):
    """A MovieLens user to look at. Only the names in PROFILES work, so no other user can be seen."""
    if name not in PROFILES:
        raise HTTPException(404, "There is no such demo profile")
    title, user, favourites = PROFILES[name]
    rated = movie_ids("rated_movies", user)
    if not set(favourites) <= set(rated):  # in other datasets, this id is somebody else
        raise HTTPException(404, "The demo profiles need the ml-latest-small data")
    rows = query(
        """SELECT movie_id, title, genres, tmdb_id FROM movies
           WHERE movie_id = ANY(%s) ORDER BY array_position(%s, movie_id)""",
        (favourites, favourites),
    )
    return {
        "name": title,
        "ratings": len(rated),
        "favourites": [tidy(r) for r in rows],
        "recommended": get_saved(user)[:10],
        "profiles": [{"key": key, "name": p[0]} for key, p in PROFILES.items()],
    }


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
