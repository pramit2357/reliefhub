import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import ROOT, User, get_db

TOKEN_HOURS = 12


def _load_secret() -> str:
    if key := os.getenv("SECRET_KEY"):
        if len(key) < 32:
            raise RuntimeError("SECRET_KEY must be at least 32 characters.")
        return key
    # Serverless instances cannot write files and must all share one key.
    if os.getenv("VERCEL"):
        raise RuntimeError("SECRET_KEY is not set. Add it to the Vercel project's environment variables.")
    path = ROOT / ".env.secret"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()


SECRET = _load_secret()


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), digest)


def make_token(user: User) -> str:
    expires = datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)
    return jwt.encode({"sub": str(user.id), "exp": expires}, SECRET, algorithm="HS256")


bearer = HTTPBearer(auto_error=False)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    user = None
    if credentials:
        try:
            claims = jwt.decode(credentials.credentials, SECRET, algorithms=["HS256"])
            user = db.get(User, int(claims["sub"]))
        except (jwt.PyJWTError, KeyError, ValueError):
            pass
    if not user:
        raise HTTPException(401, "Please sign in")
    return user


def coordinator(user: User = Depends(current_user)) -> User:
    if user.role != "coordinator":
        raise HTTPException(403, "Coordinators only")
    return user


def trusted(user: User = Depends(current_user)) -> User:
    """Coordinators, and volunteers a coordinator has verified."""
    if user.role != "coordinator" and not user.verified:
        raise HTTPException(403, "A coordinator has not verified your account yet")
    return user


def verified_volunteer(user: User = Depends(trusted)) -> User:
    if user.role != "volunteer":
        raise HTTPException(403, "Volunteers only")
    return user
