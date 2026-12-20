"""Portable database access for local SQLite or production PostgreSQL."""
from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{Path(__file__).parent / 'rentease.db'}")
POSTGRES = DATABASE_URL.startswith(("postgresql://", "postgres://"))
if POSTGRES:
    import psycopg
    from psycopg.rows import dict_row

class DB:
    def __init__(self, connection):
        self.conn = connection
    def execute(self, sql, params=()):
        if POSTGRES:
            sql = sql.replace("?", "%s")
            return self.conn.execute(sql, params)
        return self.conn.execute(sql, params)
    def one(self, sql, params=()):
        row = self.execute(sql, params).fetchone()
        return dict(row) if row is not None else None
    def all(self, sql, params=()):
        return [dict(row) for row in self.execute(sql, params).fetchall()]

@contextmanager
def db(write=False):
    if POSTGRES:
        connection = psycopg.connect(DATABASE_URL.replace("postgres://", "postgresql://", 1), row_factory=dict_row)
    else:
        path = DATABASE_URL.removeprefix("sqlite:///")
        connection = sqlite3.connect(path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        if write:
            connection.execute("BEGIN IMMEDIATE")
    try:
        yield DB(connection)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

def init_db():
    pk = "BIGSERIAL PRIMARY KEY" if POSTGRES else "INTEGER PRIMARY KEY"
    tables = [
        f"""CREATE TABLE IF NOT EXISTS users (
            id {pk}, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('owner','seeker','admin')), created_at TEXT NOT NULL)""",
        f"""CREATE TABLE IF NOT EXISTS listings (
            id {pk}, owner_id BIGINT NOT NULL REFERENCES users(id), title TEXT NOT NULL, description TEXT NOT NULL,
            city TEXT NOT NULL, locality TEXT NOT NULL, address TEXT NOT NULL,
            rent INTEGER NOT NULL CHECK(rent>0), deposit INTEGER NOT NULL CHECK(deposit>=0),
            room_type TEXT NOT NULL, gender TEXT NOT NULL, available_beds INTEGER NOT NULL CHECK(available_beds>=0),
            amenities TEXT NOT NULL, photos TEXT NOT NULL, latitude REAL, longitude REAL, updated_at TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active',
            is_demo INTEGER NOT NULL DEFAULT 0)""",
        """CREATE TABLE IF NOT EXISTS favorites (user_id BIGINT NOT NULL REFERENCES users(id),
            listing_id BIGINT NOT NULL REFERENCES listings(id), PRIMARY KEY (user_id,listing_id))""",
        f"""CREATE TABLE IF NOT EXISTS conversations (
            id {pk}, listing_id BIGINT NOT NULL REFERENCES listings(id), seeker_id BIGINT NOT NULL REFERENCES users(id),
            owner_id BIGINT NOT NULL REFERENCES users(id), updated_at TEXT NOT NULL, UNIQUE(listing_id,seeker_id))""",
        f"""CREATE TABLE IF NOT EXISTS messages (
            id {pk}, conversation_id BIGINT NOT NULL REFERENCES conversations(id), sender_id BIGINT NOT NULL REFERENCES users(id),
            body TEXT NOT NULL, created_at TEXT NOT NULL)""",
        f"""CREATE TABLE IF NOT EXISTS visits (
            id {pk}, listing_id BIGINT NOT NULL REFERENCES listings(id), seeker_id BIGINT NOT NULL REFERENCES users(id),
            owner_id BIGINT NOT NULL REFERENCES users(id), scheduled_at TEXT NOT NULL, note TEXT NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL)""",
        f"""CREATE TABLE IF NOT EXISTS reports (
            id {pk}, listing_id BIGINT NOT NULL REFERENCES listings(id), reporter_id BIGINT NOT NULL REFERENCES users(id),
            reason TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS user_blocks (
            blocker_id BIGINT NOT NULL REFERENCES users(id), blocked_id BIGINT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL, CHECK(blocker_id<>blocked_id), PRIMARY KEY(blocker_id,blocked_id))""",
        # V0.4: new tables, no backfills or changes to existing account data.
        """CREATE TABLE IF NOT EXISTS roommate_profiles (
            user_id BIGINT PRIMARY KEY REFERENCES users(id), profile_id TEXT UNIQUE NOT NULL,
            enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), city TEXT NOT NULL, city_key TEXT NOT NULL,
            budget_max INTEGER CHECK(budget_max > 0), schedule TEXT NOT NULL, cleanliness TEXT NOT NULL,
            quiet TEXT NOT NULL, updated_at TEXT NOT NULL)""",
        f"""CREATE TABLE IF NOT EXISTS notifications (
            id {pk}, user_id BIGINT NOT NULL REFERENCES users(id),
            kind TEXT NOT NULL CHECK(kind IN ('message','visit_requested','visit_updated')),
            message TEXT NOT NULL, conversation_id BIGINT REFERENCES conversations(id),
            visit_id BIGINT REFERENCES visits(id), created_at TEXT NOT NULL, read_at TEXT,
            CHECK((kind='message' AND conversation_id IS NOT NULL AND visit_id IS NULL)
               OR (kind IN ('visit_requested','visit_updated') AND visit_id IS NOT NULL AND conversation_id IS NULL)))""",
        "CREATE INDEX IF NOT EXISTS idx_roommate_city ON roommate_profiles(city_key,enabled)",
        "CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id,id)",
        "CREATE INDEX IF NOT EXISTS idx_notifications_unread ON notifications(user_id,read_at)",
        "CREATE INDEX IF NOT EXISTS idx_favorites_listing ON favorites(listing_id)",
        "CREATE INDEX IF NOT EXISTS idx_visits_listing ON visits(listing_id,status)",
        "CREATE INDEX IF NOT EXISTS idx_listings_city ON listings(city,status)",
        "CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id,id)",
        "CREATE INDEX IF NOT EXISTS idx_visits_seeker ON visits(seeker_id,owner_id)",
    ]
    with db(write=True) as conn:
        if POSTGRES:
            # Serialize startup migrations when multiple workers start together.
            conn.execute("SELECT pg_advisory_xact_lock(536910233)")
        for query in tables:
            conn.execute(query)
        # V0.3 migration: legacy listings deliberately remain "unknown" until
        # the owner confirms. General edits are not proof of availability.
        columns = {
            "availability_confirmed_at": "TEXT",
            "utilities_cost": "INTEGER CHECK (utilities_cost >= 0)",
            "food_cost": "INTEGER CHECK (food_cost >= 0)",
            "other_cost": "INTEGER CHECK (other_cost >= 0)",
        }
        if POSTGRES:
            for name, definition in columns.items():
                conn.execute(f"ALTER TABLE listings ADD COLUMN IF NOT EXISTS {name} {definition}")
        else:
            existing = {r["name"] for r in conn.all("PRAGMA table_info(listings)")}
            for name, definition in columns.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE listings ADD COLUMN {name} {definition}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_listings_available_at ON listings(availability_confirmed_at)")
