"""Optional admin creation for deployments without shell access.

Credentials are read from deployment secrets, never logged and never shipped as defaults.
Existing accounts are never promoted or given a new password.
"""
import os
from pydantic import ValidationError
from .database import db
from .schemas import Register
from .security import hash_password
from .seed import now

def bootstrap_admin():
    email=os.getenv("BOOTSTRAP_ADMIN_EMAIL")
    password=os.getenv("BOOTSTRAP_ADMIN_PASSWORD")
    if not email and not password:
        return False
    if not email or not password or len(password)<12:
        raise RuntimeError("Provide both bootstrap admin credentials; password must have at least 12 characters")
    try:
        data=Register(name=os.getenv("BOOTSTRAP_ADMIN_NAME","RentEase Admin"),email=email,
                      password=password,role="owner")
    except ValidationError:
        raise RuntimeError("Invalid bootstrap admin configuration") from None
    with db() as conn:
        existing=conn.one("SELECT role FROM users WHERE email=?",(data.email,))
        if existing:
            if existing["role"]!="admin":
                raise RuntimeError("Bootstrap admin email already belongs to a non-admin account")
            return False
        row=conn.one("""INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)
                        ON CONFLICT(email) DO NOTHING RETURNING id""",
                     (data.name,data.email,hash_password(data.password),"admin",now()))
        if row:
            return True
        existing=conn.one("SELECT role FROM users WHERE email=?",(data.email,))
        if existing and existing["role"]=="admin":
            return False
        raise RuntimeError("Bootstrap admin account could not be created safely")
