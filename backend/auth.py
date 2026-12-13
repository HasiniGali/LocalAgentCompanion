"""Password login. Run `python auth.py` once to set the password."""

import getpass
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

PASSWORD_FILE = Path(__file__).resolve().parent.parent / "database" / "auth.json"
COOKIE = "lac_session"
LIFETIME = 8 * 60 * 60  # seconds
MAX_FAILURES, LOCK_SECONDS = 5, 60

sessions: dict[str, float] = {}  # token -> expiry time; cleared on restart
failures = {"count": 0, "locked_until": 0.0}
router = APIRouter()


def hash_password(password: str, salt: bytes) -> bytes:
    # scrypt is deliberately slow, which makes guessing expensive.
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def set_password(password: str) -> None:
    salt = secrets.token_bytes(16)
    PASSWORD_FILE.parent.mkdir(exist_ok=True)
    stored = {"salt": salt.hex(), "hash": hash_password(password, salt).hex()}
    PASSWORD_FILE.write_text(json.dumps(stored))


def password_matches(password: str) -> bool:
    stored = json.loads(PASSWORD_FILE.read_text())
    attempt = hash_password(password, bytes.fromhex(stored["salt"]))
    return hmac.compare_digest(attempt, bytes.fromhex(stored["hash"]))


def require_login(request: Request) -> None:
    token = request.cookies.get(COOKIE, "")
    if sessions.get(token, 0) < time.time():
        raise HTTPException(401, "Please log in.")


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response):
    if not PASSWORD_FILE.exists():
        raise HTTPException(503, "No password set. Run: python auth.py")
    if time.time() < failures["locked_until"]:
        raise HTTPException(429, "Too many wrong attempts. Wait a minute.")
    if not password_matches(body.password):
        failures["count"] += 1
        if failures["count"] >= MAX_FAILURES:
            failures.update(count=0, locked_until=time.time() + LOCK_SECONDS)
        raise HTTPException(401, "Wrong password.")
    failures["count"] = 0
    token = secrets.token_urlsafe(32)
    sessions[token] = time.time() + LIFETIME
    response.set_cookie(
        COOKIE, token, max_age=LIFETIME, httponly=True, samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {"status": "ok"}


@router.post("/logout")
def logout(request: Request, response: Response):
    sessions.pop(request.cookies.get(COOKIE, ""), None)
    response.delete_cookie(COOKIE)
    return {"status": "ok"}


if __name__ == "__main__":
    first = getpass.getpass("New password (at least 8 characters): ")
    if len(first) < 8:
        raise SystemExit("Too short. Nothing changed.")
    if first != getpass.getpass("Type it again: "):
        raise SystemExit("Passwords differ. Nothing changed.")
    set_password(first)
    print("Password saved.")
