"""The likes table. It keeps every like for good, so the daily retrain can learn from it."""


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
