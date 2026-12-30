import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, Request

COOKIE = "vellamai_session"
ROLES = ("citizen", "officer", "responder", "admin")
SESSION_SECONDS = 8 * 3600
DUMMY = "0" * 32 + ":" + "0" * 64


def uid():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password):
    salt = secrets.token_bytes(16)
    result = hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64*1024*1024)
    return salt.hex() + ":" + result.hex()


def verify_password(password, stored):
    salt, expected = stored.split(":")
    result = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=1,
                            maxmem=64*1024*1024)
    return hmac.compare_digest(result.hex(), expected)


def email_key(value):
    value = value.strip().lower()
    if len(value)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise HTTPException(422, "Enter a valid email")
    return value


def public_account(row):
    return {key: row[key] for key in ("id","email","name","role","active","area_id")}


def user(request: Request, required=True):
    token = request.cookies.get(COOKIE)
    if token:
        with request.app.state.db.transaction() as q:
            row = q("SELECT a.* FROM accounts a JOIN auth_sessions s ON a.id=s.account_id "
                    "WHERE s.token_hash=:token AND s.expires_at>:now AND a.active=1",
                    token=digest(token), now=int(time.time())).fetchone()
        if row:
            return public_account(row)
    if required:
        raise HTTPException(401, "Sign in required")
    return None


def require(request, *roles):
    account = user(request)
    if account["role"] not in roles:
        raise HTTPException(403, "Insufficient permissions")
    return account


def audit(q, actor, action, entity):
    q("INSERT INTO audit_events(id,actor_id,action,entity_id,created_at) VALUES(:id,:actor,:action,:entity,:at)",
      id=uid(), actor=actor, action=action, entity=entity, at=now())


def notify(q, title, body, actor=None, recipient=None, zone=None):
    q("INSERT INTO notifications(id,title,body,actor_id,recipient_id,zone_id,created_at) "
      "VALUES(:id,:title,:body,:actor,:recipient,:zone,:at)", id=uid(), title=title, body=body,
      actor=actor, recipient=recipient, zone=zone, at=now())


def throttle(q, subject, max_attempts, seconds=900):
    stamp=int(time.time())
    row=q("INSERT INTO login_attempts(subject,attempts,window_end) VALUES(:key,1,:end) "
          "ON CONFLICT(subject) DO UPDATE SET attempts=CASE WHEN login_attempts.window_end<=:now "
          "THEN 1 ELSE login_attempts.attempts+1 END, window_end=CASE WHEN login_attempts.window_end<=:now "
          "THEN :end ELSE login_attempts.window_end END RETURNING attempts",
          key=digest(subject),end=stamp+seconds,now=stamp).fetchone()
    return row["attempts"]<=max_attempts
