"""Real, self-hosted authentication.

* Argon2id password hashing (argon2-cffi)
* Signed JWT session stored in an HttpOnly, SameSite=Strict cookie (not readable by JS)
* token_version on the user row => logout-everywhere / invalidation on password change
* Rate limiting of login and reset attempts
* Single-use, hashed, expiring password-reset tokens (delivered by SMTP)
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import smtplib
import time
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
from fastapi import Depends, HTTPException, Request, Response, status

from . import config
from .db import get_conn

log = logging.getLogger("auth")
ph = PasswordHasher()
_DUMMY_HASH = ph.hash(secrets.token_urlsafe(16))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- validation
def normalize_email(email: str) -> str:
    try:
        v = validate_email(email.strip(), check_deliverability=False)
    except EmailNotValidError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Invalid email address: {e}")
    return v.normalized.lower()


def password_problems(pw: str) -> list[str]:
    problems = []
    if len(pw) < 8:
        problems.append("at least 8 characters")
    if not re.search(r"[a-z]", pw):
        problems.append("a lowercase letter")
    if not re.search(r"[A-Z]", pw):
        problems.append("an uppercase letter")
    if not re.search(r"\d", pw):
        problems.append("a number")
    if not re.search(r"[^A-Za-z0-9]", pw):
        problems.append("a symbol")
    if len(pw) > 128:
        problems.append("at most 128 characters")
    return problems


def require_strong_password(pw: str) -> None:
    p = password_problems(pw)
    if p:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Password must contain " + ", ".join(p) + ".")


# ---------------------------------------------------------------- rate limiting
def rate_limit(key: str, limit: int, window_s: int) -> None:
    t = time.time()
    with get_conn() as c:
        c.execute("DELETE FROM login_attempts WHERE ts < ?", (t - 3600,))
        n = c.execute("SELECT COUNT(*) FROM login_attempts WHERE key=? AND ts>?", (key, t - window_s)).fetchone()[0]
        if n >= limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Please wait a few minutes and try again.")
        c.execute("INSERT INTO login_attempts(key, ts) VALUES(?,?)", (key, t))


def clear_rate(key: str) -> None:
    with get_conn() as c:
        c.execute("DELETE FROM login_attempts WHERE key=?", (key,))


# ---------------------------------------------------------------- users
def create_user(full_name: str, email: str, password: str) -> dict:
    full_name = full_name.strip()
    if not (1 <= len(full_name) <= 100):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Full name is required (max 100 characters).")
    email = normalize_email(email)
    from . import config as _cfg
    if not _cfg.SIGNUP_ENABLED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account creation is disabled. Contact your administrator.")
    if _cfg.ALLOWED_EMAIL_DOMAINS and email.rsplit("@", 1)[-1] not in _cfg.ALLOWED_EMAIL_DOMAINS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is restricted to company email addresses (" + ", ".join("@" + d for d in _cfg.ALLOWED_EMAIL_DOMAINS) + ").")
    require_strong_password(password)
    uid = str(uuid.uuid4())
    with get_conn() as c:
        if c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
        c.execute(
            "INSERT INTO users(id,email,full_name,password_hash,created_at) VALUES(?,?,?,?,?)",
            (uid, email, full_name, ph.hash(password), now_utc().isoformat()),
        )
    return get_user(uid)


def get_user(uid: str) -> dict | None:
    with get_conn() as c:
        r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return dict(r) if r else None


def public_user(u: dict) -> dict:
    return {
        "id": u["id"],
        "email": u["email"],
        "full_name": u["full_name"],
        "created_at": u["created_at"],
        "ai_consent": bool(u["ai_consent"]),
        "preferences": json.loads(u.get("preferences") or "{}"),
    }


def authenticate(email: str, password: str) -> dict:
    try:
        email = normalize_email(email)
    except HTTPException:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    with get_conn() as c:
        r = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not r:
        # equalise timing to avoid account enumeration
        try:
            ph.verify(_DUMMY_HASH, password)
        except Exception:
            pass
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    try:
        ph.verify(r["password_hash"], password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    if ph.check_needs_rehash(r["password_hash"]):
        with get_conn() as c:
            c.execute("UPDATE users SET password_hash=? WHERE id=?", (ph.hash(password), r["id"]))
    return dict(r)


def change_password(user: dict, current: str, new: str) -> None:
    try:
        ph.verify(user["password_hash"], current)
    except Exception:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    require_strong_password(new)
    with get_conn() as c:
        c.execute(
            "UPDATE users SET password_hash=?, token_version=token_version+1 WHERE id=?",
            (ph.hash(new), user["id"]),
        )


# ---------------------------------------------------------------- sessions
def issue_session(response: Response, user: dict, remember: bool) -> None:
    exp = now_utc() + (timedelta(days=config.REMEMBER_DAYS) if remember else timedelta(hours=config.SESSION_HOURS))
    token = jwt.encode(
        {"sub": user["id"], "tv": user["token_version"], "exp": exp, "iat": now_utc(), "jti": secrets.token_hex(8)},
        config.JWT_SECRET,
        algorithm=config.JWT_ALG,
    )
    response.set_cookie(
        config.COOKIE_NAME,
        token,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="strict",
        max_age=int((exp - now_utc()).total_seconds()) if remember else None,
        path="/",
    )


def clear_session(response: Response) -> None:
    response.delete_cookie(config.COOKIE_NAME, path="/", samesite="strict", secure=config.COOKIE_SECURE, httponly=True)


def current_user(request: Request) -> dict:
    token = request.cookies.get(config.COOKIE_NAME)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated.")
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALG])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired. Please sign in again.")
    user = get_user(payload.get("sub", ""))
    if not user or user["token_version"] != payload.get("tv"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session is no longer valid. Please sign in again.")
    return user


def revoke_all_sessions(user_id: str) -> None:
    with get_conn() as c:
        c.execute("UPDATE users SET token_version=token_version+1 WHERE id=?", (user_id,))


AuthUser = Depends(current_user)


# ---------------------------------------------------------------- password reset
def _hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def start_password_reset(email: str) -> str | None:
    """Create a reset token. Returns the link (only used when dev exposure is enabled)."""
    try:
        email = normalize_email(email)
    except HTTPException:
        return None
    with get_conn() as c:
        r = c.execute("SELECT id, full_name FROM users WHERE email=?", (email,)).fetchone()
        if not r:
            return None
        token = secrets.token_urlsafe(32)
        c.execute(
            "INSERT INTO reset_tokens(token_hash,user_id,expires_at) VALUES(?,?,?)",
            (_hash_token(token), r["id"], (now_utc() + timedelta(minutes=30)).isoformat()),
        )
    link = f"{config.APP_URL.rstrip('/')}/reset-password?token={token}"
    _send_reset_email(email, r["full_name"], link)
    return link


def _send_reset_email(to: str, name: str, link: str) -> None:
    if not config.SMTP_HOST:
        log.warning("SMTP not configured. Password reset link for %s: %s", to, link)
        return
    msg = EmailMessage()
    msg["Subject"] = "Reset your Data Analyser password"
    msg["From"] = config.SMTP_FROM
    msg["To"] = to
    msg.set_content(
        f"Hi {name},\n\nUse the link below to reset your Data Analyser password. "
        f"It expires in 30 minutes and can be used once.\n\n{link}\n\n"
        "If you did not request this, you can ignore this email."
    )
    try:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as s:
            s.starttls()
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD or "")
            s.send_message(msg)
    except Exception as e:  # pragma: no cover - depends on infra
        log.error("Failed to send reset email: %s", e)


def complete_password_reset(token: str, new_password: str) -> None:
    require_strong_password(new_password)
    th = _hash_token(token)
    with get_conn() as c:
        r = c.execute("SELECT * FROM reset_tokens WHERE token_hash=?", (th,)).fetchone()
        if not r or r["used"] or datetime.fromisoformat(r["expires_at"]) < now_utc():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is invalid or has expired.")
        c.execute("UPDATE reset_tokens SET used=1 WHERE token_hash=?", (th,))
        c.execute(
            "UPDATE users SET password_hash=?, token_version=token_version+1 WHERE id=?",
            (ph.hash(new_password), r["user_id"]),
        )
