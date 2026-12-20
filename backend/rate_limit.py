"""Database-backed, fixed-window throttling for authentication and write endpoints.

Keys are HMAC-derived instead of storing raw email addresses or IPs.
A reverse proxy must correctly supply trusted remote-address information.
"""
import hashlib
import hmac
import time
from fastapi import HTTPException, Request
from .database import db
from .security import SECRET

WINDOW_SECONDS = 15 * 60

def init_rate_limit_table():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS auth_rate_limits (
            bucket TEXT PRIMARY KEY,
            window_end BIGINT NOT NULL,
            attempts INTEGER NOT NULL
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_auth_rate_expiry ON auth_rate_limits(window_end)")

def check_auth_rate(request: Request, action: str, email: str):
    now = int(time.time())
    window = now - now % WINDOW_SECONDS
    expires = window + WINDOW_SECONDS
    address = request.client.host if request.client else "unknown"
    identity = email.strip().lower()[:254]
    ip_cap, pair_cap = (40, 8) if action == "login" else (15, 4)
    keys = [(f"{action}|ip|{address}|{window}", ip_cap),
            (f"{action}|ip-email|{address}|{identity}|{window}", pair_cap)]
    blocked = False
    with db() as conn:
        conn.execute("DELETE FROM auth_rate_limits WHERE window_end<=?", (now,))
        for material, limit in keys:
            bucket = hmac.new(SECRET.encode(), material.encode(), hashlib.sha256).hexdigest()
            row = conn.one("""INSERT INTO auth_rate_limits(bucket,window_end,attempts)
                         VALUES(?,?,1) ON CONFLICT(bucket) DO UPDATE SET attempts=auth_rate_limits.attempts+1
                         RETURNING attempts""", (bucket, expires))
            blocked = blocked or row["attempts"] > limit
    if blocked:
        raise HTTPException(429, "Too many authentication attempts. Please try again later.",
                            headers={"Retry-After": str(max(1,expires-now))})

# Per-account budgets stop one registered user flooding other users or shared
# image storage. Authentication buckets and these write buckets are independent.
WRITE_LIMITS = {"message": 120, "visit": 30, "report": 20, "upload": 30}


def check_write_rate(user_id: int, action: str):
    now = int(time.time())
    window = now - now % WINDOW_SECONDS
    expires = window + WINDOW_SECONDS
    material = f"write|{action}|{user_id}|{window}"
    bucket = hmac.new(SECRET.encode(), material.encode(), hashlib.sha256).hexdigest()
    with db() as conn:
        conn.execute("DELETE FROM auth_rate_limits WHERE window_end<=?", (now,))
        row = conn.one("""INSERT INTO auth_rate_limits(bucket,window_end,attempts)
                     VALUES(?,?,1) ON CONFLICT(bucket) DO UPDATE SET attempts=auth_rate_limits.attempts+1
                     RETURNING attempts""", (bucket, expires))
    if row["attempts"] > WRITE_LIMITS[action]:
        raise HTTPException(429, "Too many requests. Please try again later.",
                            headers={"Retry-After": str(max(1,expires-now))})
