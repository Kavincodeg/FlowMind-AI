"""
FlowMind AI - Seeded Accounts, Salted Password Hashing, Session Tokens & Attempt Limiter
Uses Python standard library only (no extra dependencies, no database, no files).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

from backend.security.models import PRECONFIGURED_PERSONAS, UserContext

logger = logging.getLogger(__name__)

DEFAULT_DEMO_LOGIN_PASSWORD = "FlowMind-Demo-2026"
SESSION_TTL_SECONDS = 8 * 60 * 60  # 8 hours
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60  # 15 minutes

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_MAXMEM = 32 * 1024 * 1024

_DUMMY_SALT = b"flowmind-dummy-salt-00"
_DUMMY_DIGEST = hashlib.scrypt(
    b"dummy-password-for-timing",
    salt=_DUMMY_SALT,
    n=_SCRYPT_N,
    r=_SCRYPT_R,
    p=_SCRYPT_P,
    maxmem=_SCRYPT_MAXMEM,
    dklen=32,
)


def get_auth_mode() -> str:
    """Return 'login' when AUTH_MODE=login (case-insensitive), else 'persona'."""
    if os.getenv("AUTH_MODE", "persona").strip().lower() == "login":
        return "login"
    return "persona"


def _configured_password() -> str:
    val = os.getenv("DEMO_LOGIN_PASSWORD", "")
    return val if val else DEFAULT_DEMO_LOGIN_PASSWORD


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
        dklen=32,
    )


@dataclass(frozen=True)
class SeededAccount:
    username: str
    user: UserContext
    salt: bytes
    password_digest: bytes


# Build deterministic user directory keyed cleanly by user_id and username
_USERS_BY_ID: Dict[str, UserContext] = {}
_PERSONA_USERNAMES: Dict[str, UserContext] = {}
for _p in PRECONFIGURED_PERSONAS.values():
    _uname = ".".join(_p.name.lower().split())
    # Copy without exposing persona bearer token in login mode
    _clean_user = UserContext(
        user_id=_p.user_id,
        name=_p.name,
        role=_p.role,
        department=_p.department,
        token="",
    )
    _USERS_BY_ID[_clean_user.user_id] = _clean_user
    _PERSONA_USERNAMES[_uname] = _clean_user

_STORE_LOCK = threading.Lock()
_CACHED_PW_FP: Optional[bytes] = None
_CACHED_ACCOUNTS: Dict[str, SeededAccount] = {}


def _get_seeded_accounts() -> Dict[str, SeededAccount]:
    """Build or refresh salted scrypt account table when configured password changes."""
    global _CACHED_PW_FP, _CACHED_ACCOUNTS
    pw = _configured_password()
    pw_fp = hashlib.sha256(pw.encode("utf-8")).digest()
    with _STORE_LOCK:
        if _CACHED_PW_FP != pw_fp or not _CACHED_ACCOUNTS:
            accounts: Dict[str, SeededAccount] = {}
            for uname, user_ctx in _PERSONA_USERNAMES.items():
                salt = secrets.token_bytes(16)
                digest = _hash_password(pw, salt)
                accounts[uname] = SeededAccount(
                    username=uname,
                    user=user_ctx,
                    salt=salt,
                    password_digest=digest,
                )
            _CACHED_ACCOUNTS = accounts
            _CACHED_PW_FP = pw_fp
        return _CACHED_ACCOUNTS


def authenticate_user(username: str, password: str) -> Optional[Tuple[str, UserContext]]:
    """
    Verify username + password using salted scrypt and constant-time comparison.
    Always runs scrypt even for unknown usernames to keep timing uniform.
    """
    norm_user = (username or "").strip().lower()
    accounts = _get_seeded_accounts()
    acct = accounts.get(norm_user)

    if acct is None:
        candidate = _hash_password(password or "", _DUMMY_SALT)
        hmac.compare_digest(candidate, _DUMMY_DIGEST)
        return None

    candidate = _hash_password(password or "", acct.salt)
    if not hmac.compare_digest(candidate, acct.password_digest):
        return None
    return acct.username, acct.user


# ----------------------------------------------------------------------
# Stateless HMAC-SHA256 Session Tokens (8-hour expiry)
# ----------------------------------------------------------------------
_SECRET_LOCK = threading.Lock()
_EPHEMERAL_SESSION_SECRET: Optional[bytes] = None
_STARTUP_WARNINGS_LOGGED = False


def _get_session_secret() -> bytes:
    """Return signing key from SESSION_SECRET or generate one ephemeral random key."""
    global _EPHEMERAL_SESSION_SECRET
    env_secret = os.getenv("SESSION_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    with _SECRET_LOCK:
        if _EPHEMERAL_SESSION_SECRET is None:
            _EPHEMERAL_SESSION_SECRET = secrets.token_bytes(32)
            logger.warning(
                "SESSION_SECRET is not set; generated an ephemeral signing key "
                "(active sessions will end on restart)."
            )
        return _EPHEMERAL_SESSION_SECRET


def log_login_mode_startup_warnings() -> None:
    """Log safe startup warnings once when running in login mode with default settings."""
    global _STARTUP_WARNINGS_LOGGED
    if get_auth_mode() != "login" or _STARTUP_WARNINGS_LOGGED:
        return
    _STARTUP_WARNINGS_LOGGED = True
    if not os.getenv("DEMO_LOGIN_PASSWORD", ""):
        logger.warning(
            "Default demo credentials are active because DEMO_LOGIN_PASSWORD is not set."
        )
    _get_session_secret()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_session_token(
    user: UserContext,
    now_fn: Callable[[], float] = time.time,
    ttl_seconds: int = SESSION_TTL_SECONDS,
) -> Tuple[str, int]:
    """Create an HMAC-SHA256 signed session token returning (token, expires_at_epoch)."""
    now = int(now_fn())
    exp = now + int(ttl_seconds)
    payload = {"sub": user.user_id, "iat": now, "exp": exp}
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(_get_session_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    token = f"{payload_b64}.{_b64url_encode(sig)}"
    return token, exp


def verify_session_token(
    token: str,
    now_fn: Callable[[], float] = time.time,
) -> Optional[UserContext]:
    """Verify signed session token and expiry; return UserContext or None."""
    if not token or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None

    payload_b64, sig_b64 = parts
    try:
        expected_sig = hmac.new(
            _get_session_secret(), payload_b64.encode("ascii"), hashlib.sha256
        ).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None

    if not isinstance(payload, dict):
        return None
    sub = payload.get("sub")
    exp = payload.get("exp")
    if not isinstance(sub, str) or not isinstance(exp, (int, float)):
        return None
    if int(now_fn()) > int(exp):
        return None
    return _USERS_BY_ID.get(sub)


# ----------------------------------------------------------------------
# Brute-Force LoginAttemptLimiter (5 failures -> 15-minute lockout)
# ----------------------------------------------------------------------
class LoginAttemptLimiter:
    """In-memory per-(username, client_ip) failed login tracker with injectable clock."""

    def __init__(
        self,
        max_attempts: int = MAX_FAILED_ATTEMPTS,
        lockout_seconds: int = LOCKOUT_SECONDS,
        now_fn: Callable[[], float] = time.time,
    ) -> None:
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self.now_fn = now_fn
        self._lock = threading.Lock()
        # key -> (fail_count, locked_until_epoch)
        self._state: Dict[str, Tuple[int, float]] = {}

    @staticmethod
    def _key(username: str, client_ip: str) -> str:
        return f"{(username or '').strip().lower()}|{(client_ip or 'unknown').strip()}"

    def is_locked(self, username: str, client_ip: str) -> bool:
        key = self._key(username, client_ip)
        now = self.now_fn()
        with self._lock:
            entry = self._state.get(key)
            if not entry:
                return False
            count, locked_until = entry
            if locked_until > now:
                return True
            if locked_until > 0 and now >= locked_until:
                # Lock expired; clear stale record
                del self._state[key]
            return False

    def record_failure(self, username: str, client_ip: str) -> bool:
        """Record a failed attempt; return True if this attempt triggered a lock."""
        key = self._key(username, client_ip)
        now = self.now_fn()
        with self._lock:
            count, locked_until = self._state.get(key, (0, 0.0))
            if locked_until > 0 and now >= locked_until:
                count = 0
                locked_until = 0.0
            count += 1
            if count >= self.max_attempts:
                locked_until = now + self.lockout_seconds
                self._state[key] = (count, locked_until)
                return True
            self._state[key] = (count, 0.0)
            return False

    def reset(self, username: str, client_ip: str) -> None:
        key = self._key(username, client_ip)
        with self._lock:
            self._state.pop(key, None)

    def clear_all(self) -> None:
        with self._lock:
            self._state.clear()


login_limiter = LoginAttemptLimiter()
