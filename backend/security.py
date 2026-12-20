"""Password hashing and signed short-lived access tokens."""
import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import HTTPException, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from .database import db

SECRET = os.getenv("JWT_SECRET") or secrets.token_hex(32)
if os.getenv("ENVIRONMENT") == "production" and (not os.getenv("JWT_SECRET") or len(SECRET)<32):
    raise RuntimeError("A unique JWT_SECRET of at least 32 characters is required in production")
bearer = HTTPBearer(auto_error=False)

def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600000).hex()
    return f"{salt}.{digest}"

def check_password(password, encoded):
    try:
        salt, digest = encoded.split(".", 1)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600000).hex()
        return secrets.compare_digest(actual, digest)
    except ValueError:
        return False

def token_for(user):
    return jwt.encode({"sub": str(user["id"]), "exp": datetime.now(timezone.utc)+timedelta(hours=12),
                       "iat": datetime.now(timezone.utc), "aud": "rentease"}, SECRET, algorithm="HS256")

def user_from_token(token):
    try:
        claims = jwt.decode(token, SECRET, algorithms=["HS256"], audience="rentease", options={"require":["sub","exp","iat"]})
        uid = int(claims["sub"])
        if not 0 < uid <= 2**63-1:
            raise ValueError("Invalid account identifier")
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        raise HTTPException(401, "Invalid or expired session")
    with db() as conn:
        user = conn.one("SELECT id,name,email,role FROM users WHERE id=?", (uid,))
    if not user:
        raise HTTPException(401, "Account not found")
    return user

def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials is None:
        raise HTTPException(401, "Please sign in")
    return user_from_token(credentials.credentials)

def require_role(user, role):
    if user["role"] != role:
        raise HTTPException(403, f"Only {role} accounts can do this")
