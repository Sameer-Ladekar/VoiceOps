"""Login. A customer gives a password once and gets a signed token that proves who they are."""
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from voiceops.db import pool
from voiceops.settings import settings


# ---------- Passwords ----------

def scrypt(password, salt):
    """A slow hash on purpose, so a stolen database is hard to turn back into passwords."""
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password):
    salt = os.urandom(16)       # different for every customer, so equal passwords get different hashes
    return salt.hex() + ":" + scrypt(password, salt).hex()


def is_right_password(password, password_hash):
    salt, expected = (bytes.fromhex(part) for part in password_hash.split(":"))
    return hmac.compare_digest(scrypt(password, salt), expected)


NO_CUSTOMER = hash_password("nobody has this password")


# ---------- Tokens ----------

def log_in(username, password):
    """The customer can type a username or an email. Only an email has an @."""
    column = "email" if "@" in username else "username"
    with pool.connection() as conn:
        customer = conn.execute(f"SELECT * FROM customers WHERE lower({column}) = lower(%s)", (username,)).fetchone()
    # An unknown username does the same slow work, so the time taken doesn't show which usernames exist
    right = is_right_password(password, customer["password_hash"] if customer else NO_CUSTOMER)
    if not customer or not right:
        raise HTTPException(401, "Wrong username, email or password.")
    expires = datetime.now(timezone.utc) + timedelta(hours=settings.login_hours)
    return jwt.encode({"sub": str(customer["id"]), "exp": expires}, settings.auth_secret, algorithm="HS256")


def get_customer(token: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]):
    """Return the logged-in customer. FastAPI runs this before every endpoint that asks for it."""
    not_logged_in = HTTPException(401, "Please log in first.", headers={"WWW-Authenticate": "Bearer"})
    if token is None:
        raise not_logged_in
    try:
        claims = jwt.decode(token.credentials, settings.auth_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.InvalidTokenError:
        raise not_logged_in
    with pool.connection() as conn:
        customer = conn.execute("SELECT id, username, is_staff FROM customers WHERE id = %s", (int(claims["sub"]),)).fetchone()
    if customer is None:
        raise not_logged_in
    return customer


Customer = Annotated[dict, Depends(get_customer)]


def get_staff(customer: Customer):
    if not customer["is_staff"]:
        raise HTTPException(403, "Only the store's staff can do this.")
    return customer
