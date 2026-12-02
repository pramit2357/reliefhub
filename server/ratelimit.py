"""Rate limits counted in the database, so every serverless instance shares one count."""

import hmac
import ipaddress
import os
from datetime import timedelta
from math import ceil

from fastapi import HTTPException, Request
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from .auth import SECRET
from .db import SQLITE, Hit, now

# (calls allowed, per how long)
FAILED_SIGN_INS_PER_ACCOUNT = (5, timedelta(minutes=15))  # one visitor guessing one account
FAILED_SIGN_INS_PER_VISITOR = (30, timedelta(minutes=15))  # one visitor guessing many accounts
# Generous on purpose: a whole shelter or mobile network can share one address.
HELP_REQUESTS_PER_VISITOR = (30, timedelta(minutes=10))


def client_address(request: Request) -> str:
    # Vercel overwrites X-Forwarded-For with the visitor's address. Elsewhere a caller could forge it.
    # shortcut: behind another proxy everyone shares its address; configure uvicorn --forwarded-allow-ips then.
    forwarded = request.headers.get("x-forwarded-for", "") if os.getenv("VERCEL") else ""
    host = forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if ip.version == 4:
        return host
    # One phone or home usually holds a whole IPv6 /64, so it counts as one visitor.
    return str(ip.ipv4_mapped or ipaddress.ip_network(f"{ip}/64", strict=False))


def take(db: Session, key: str, limit: tuple[int, timedelta], refusal: str) -> Hit:
    """Use one of the allowed calls for `key`, or answer 429. Returns it so it can be given back."""
    allowed, window = limit
    key = hmac.new(SECRET.encode(), key.encode(), "sha256").hexdigest()  # store no addresses or emails

    # One caller at a time per key, so simultaneous calls cannot all slip under the limit.
    # SQLite needs no lock of its own: the delete below already makes other writers wait.
    if not SQLITE:
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key})
    current = now()
    db.execute(delete(Hit).where(Hit.expires <= current))
    used, first_free = db.execute(select(func.count(Hit.id), func.min(Hit.expires)).where(Hit.key == key)).one()
    if used >= allowed:
        seconds = max(1, ceil((first_free - current).total_seconds()))
        minutes = ceil(seconds / 60)
        raise HTTPException(
            429,
            f"{refusal} Try again in {minutes} minute{'' if minutes == 1 else 's'}.",
            headers={"Retry-After": str(seconds)},
        )
    hit = Hit(key=key, expires=current + window)
    db.add(hit)
    db.commit()
    return hit
