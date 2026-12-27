"""
The tables that keep each user's choices for good.

likes      the daily retrain learns from these
dismissed  "Not interested". These are only hidden, and never used for training
"""


def create_likes_table(conn):
    with conn.transaction():
        # The lock stops two programs from creating the table at the same moment
        conn.execute("SELECT pg_advisory_xact_lock(20261)")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS likes (
                   user_id  INTEGER NOT NULL,
                   movie_id INTEGER NOT NULL,
                   liked_at TIMESTAMPTZ NOT NULL,
                   PRIMARY KEY (user_id, movie_id)
               )"""
        )


def create_dismissed_table(conn):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(20261)")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS dismissed (
                   user_id      INTEGER NOT NULL,
                   movie_id     INTEGER NOT NULL,
                   dismissed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                   PRIMARY KEY (user_id, movie_id)
               )"""
        )
