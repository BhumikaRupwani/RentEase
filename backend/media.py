"""Durable, same-origin image storage for small deployments.

Stores normalized JPEG bytes in the application's relational database so media
survives ephemeral container restarts. For larger deployments use object storage.
"""
import os
import re
from pathlib import Path
from .database import db, POSTGRES

MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_MEDIA_TOTAL_BYTES = int(os.getenv("MEDIA_QUOTA_BYTES", str(200 * 1024 * 1024)))

def init_media_table():
    binary_type = "BYTEA" if POSTGRES else "BLOB"
    with db() as conn:
        conn.execute(f"""CREATE TABLE IF NOT EXISTS media_images (
            filename TEXT PRIMARY KEY,
            content {binary_type} NOT NULL
        )""")

def store_image(filename: str, content: bytes) -> None:
    if not content or len(content) > MAX_IMAGE_BYTES:
        raise ValueError("Normalized image must be at most 2 MB")
    with db() as conn:
        # Serialize the quota check and write so concurrent requests cannot
        # exceed the configured storage cap.
        if POSTGRES:
            conn.execute("LOCK TABLE media_images IN SHARE ROW EXCLUSIVE MODE")
        else:
            conn.execute("BEGIN IMMEDIATE")
        used = conn.one("SELECT COALESCE(SUM(LENGTH(content)),0) AS total FROM media_images")["total"]
        if used + len(content) > MAX_MEDIA_TOTAL_BYTES:
            raise ValueError("Image storage quota reached")
        conn.execute("INSERT INTO media_images(filename,content) VALUES(?,?)",
                     (filename, content))

def get_image(filename: str) -> bytes | None:
    with db() as conn:
        row = conn.one("SELECT content FROM media_images WHERE filename=?", (filename,))
    if row:
        return bytes(row["content"])
    # Preserve access to JPEGs from V0.1 local development instances. New
    # uploads are database-only; production never relies on local disk.
    if os.getenv("ENVIRONMENT") != "production" and re.fullmatch(r"[0-9a-f]{32}\.jpg", filename):
        directory = Path(os.getenv("UPLOAD_DIR", str(Path(__file__).parent / "uploads"))).resolve()
        candidate = (directory / filename).resolve()
        if candidate.parent == directory and candidate.is_file() and candidate.stat().st_size <= MAX_IMAGE_BYTES:
            return candidate.read_bytes()
    return None
