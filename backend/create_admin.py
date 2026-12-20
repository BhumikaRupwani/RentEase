"""Interactive administrative account provisioning: python -m backend.create_admin."""
from getpass import getpass
import sys
from pydantic import ValidationError
from .database import db,init_db
from .schemas import Register
from .security import hash_password
from .seed import now

def main():
    name=input("Admin display name: ")
    email=input("Admin email: ")
    password=getpass("Password (at least 12 characters): ")
    confirm=getpass("Confirm password: ")
    if len(password)<12 or password!=confirm:
        print("Passwords must match and contain at least 12 characters.",file=sys.stderr)
        return 1
    try:
        data=Register(name=name,email=email,password=password,role="owner")
    except ValidationError:
        print("Invalid name, email or password.",file=sys.stderr)
        return 1
    init_db()
    with db() as conn:
        row=conn.one("""INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)
                      ON CONFLICT(email) DO NOTHING RETURNING id""",
                     (data.name,data.email,hash_password(data.password),"admin",now()))
    if not row:
        print("An account already exists with this email; no role was changed.",file=sys.stderr)
        return 1
    print("Admin account created.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
