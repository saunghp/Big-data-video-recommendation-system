"""
Guests: visitors who have liked or dismissed something. There is no login.

The browser keeps a random secret code in a cookie, and PostgreSQL keeps only the
code's hash. Nobody can become a guest by reading the database or guessing an id.
"""

import hashlib
import secrets

from psycopg.rows import tuple_row

FIRST_GUEST = 1_000_000_000  # MovieLens ids stay far below this, also in the 32M dataset
KEEP_DAYS = 90  # guests who have not visited for this long are deleted
MIN_LIKES = 20  # the retrain learns only from guests with at least this many likes


def rows(conn, sql, params=()):
    return conn.cursor(row_factory=tuple_row).execute(sql, params).fetchall()


def create_guests_table(conn):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(20261)")
        # An identity column never gives out the same number twice
        conn.execute(
            f"""CREATE TABLE IF NOT EXISTS guests (
                   guest_id   INTEGER GENERATED ALWAYS AS IDENTITY
                              (START WITH {FIRST_GUEST} MINVALUE {FIRST_GUEST}) PRIMARY KEY,
                   code_hash  BYTEA NOT NULL UNIQUE,
                   last_visit TIMESTAMPTZ NOT NULL DEFAULT now(),
                   last_event BIGINT NOT NULL DEFAULT 0
               )"""
        )
        # The time of the newest event that Spark has finished. Older databases lack it
        conn.execute(
            "ALTER TABLE guests ADD COLUMN IF NOT EXISTS last_event BIGINT NOT NULL DEFAULT 0"
        )


def hash_code(code):
    # A plain hash is enough, because a code of 256 random bits can't be guessed
    return hashlib.sha256(code.encode()).digest()


def create_guest(conn):
    """Returns the new id, and the code that only the browser will know."""
    code = secrets.token_urlsafe(32)
    sql = "INSERT INTO guests (code_hash) VALUES (%s) RETURNING guest_id"
    return rows(conn, sql, (hash_code(code),))[0][0], code


def find_guest(conn, code):
    """Returns the guest's id and whether this is a new visit, or (None, False)."""
    found = rows(
        conn,
        """SELECT guest_id, last_visit < now() - interval '1 hour' FROM guests
           WHERE code_hash = %s AND last_visit > now() - make_interval(days => %s)""",
        (hash_code(code), KEEP_DAYS),
    )
    if not found:
        return None, False
    guest, new_visit = found[0]
    if new_visit:
        conn.execute("UPDATE guests SET last_visit = now() WHERE guest_id = %s", (guest,))
    return guest, new_visit


def lock_guests(conn, ids):
    """Returns the ids that exist, and keeps them from being deleted until the commit."""
    sql = "SELECT guest_id FROM guests WHERE guest_id = ANY(%s) ORDER BY guest_id FOR KEY SHARE"
    return [guest for guest, in rows(conn, sql, (list(ids),))]


def delete_guests(conn, ids):
    """Remove guests and all their choices. The caller also clears Redis."""
    # Taking the guests first makes this wait for a like that is being saved right now
    conn.execute(
        "SELECT 1 FROM guests WHERE guest_id = ANY(%s) ORDER BY guest_id FOR UPDATE", (ids,)
    )
    conn.execute("DELETE FROM guests WHERE guest_id = ANY(%s)", (ids,))
    for table in ("likes", "dismissed", "recommendations", "rated_movies"):
        conn.execute(f"DELETE FROM {table} WHERE user_id = ANY(%s)", (ids,))


def delete_old_guests(conn):
    """Their live lists are gone already, because Redis keeps those for only 7 days."""
    with conn.transaction():
        old = rows(
            conn,
            """SELECT guest_id FROM guests WHERE last_visit <= now() - make_interval(days => %s)
               ORDER BY guest_id FOR UPDATE""",
            (KEEP_DAYS,),
        )
        if old:
            delete_guests(conn, [guest for guest, in old])
    return len(old)
