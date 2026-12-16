"""Signed, short-lived acknowledgement capabilities for PigPulse alerts.

The token is an HMAC-SHA-256 authenticated JSON payload.  It deliberately carries
only the alert ID, acting operator, issuance/expiry time, and a random nonce; it
is not a login/session token.  A caller must still authorize the operator before
issuing it, and durable storage must record the nonce after a successful action
to enforce one-time use across process restarts.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass


_MAX_TTL_SECONDS = 900
_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,128}$")


class AckTokenError(ValueError):
    """Raised when a token is malformed, altered, or context-mismatched."""


class ExpiredTokenError(AckTokenError):
    """Raised when a token's expiry is in the past."""


class ReplayTokenError(AckTokenError):
    """Raised when a nonce has already been consumed."""


@dataclass(frozen=True)
class AckClaims:
    alert_id: str
    actor_id: str
    iat: int
    exp: int
    nonce: str


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    if not value or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise AckTokenError("invalid token encoding")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _validate_id(label: str, value: str) -> None:
    if not isinstance(value, str) or not _ID_PATTERN.fullmatch(value):
        raise ValueError(f"{label} must be 3–128 URL-safe identifier characters")


class AckTokenService:
    """Issues and validates alert-bound, operator-bound acknowledgement tokens."""

    def __init__(self, secret: bytes, now: Callable[[], float] = time.time) -> None:
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("secret must contain at least 32 random bytes")
        self._secret = secret
        self._now = now
        self._consumed_nonces: set[str] = set()

    def issue(self, alert_id: str, actor_id: str, ttl_seconds: int = 300) -> str:
        _validate_id("alert_id", alert_id)
        _validate_id("actor_id", actor_id)
        if not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= _MAX_TTL_SECONDS:
            raise ValueError(f"ttl_seconds must be 1–{_MAX_TTL_SECONDS}")
        iat = int(self._now())
        payload = {
            "actor_id": actor_id,
            "alert_id": alert_id,
            "exp": iat + ttl_seconds,
            "iat": iat,
            "nonce": secrets.token_urlsafe(24),
            "v": 1,
        }
        encoded = _b64encode(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        signature = _b64encode(hmac.new(self._secret, encoded.encode("ascii"), hashlib.sha256).digest())
        return encoded + "." + signature

    def verify(self, token: str, alert_id: str, actor_id: str) -> AckClaims:
        _validate_id("alert_id", alert_id)
        _validate_id("actor_id", actor_id)
        if not isinstance(token, str) or token.count(".") != 1 or len(token) > 2048:
            raise AckTokenError("malformed token")
        encoded, supplied_signature = token.split(".")
        expected_signature = _b64encode(hmac.new(self._secret, encoded.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise AckTokenError("invalid token signature")
        try:
            payload = json.loads(_b64decode(encoded))
            claims = AckClaims(
                alert_id=payload["alert_id"], actor_id=payload["actor_id"],
                iat=payload["iat"], exp=payload["exp"], nonce=payload["nonce"],
            )
        except (KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AckTokenError("invalid token payload") from exc
        if payload.get("v") != 1 or not all(isinstance(x, int) for x in (claims.iat, claims.exp)):
            raise AckTokenError("invalid token payload")
        _validate_id("token alert_id", claims.alert_id)
        _validate_id("token actor_id", claims.actor_id)
        if not isinstance(claims.nonce, str) or len(claims.nonce) < 20:
            raise AckTokenError("invalid token nonce")
        if claims.exp <= claims.iat or claims.exp - claims.iat > _MAX_TTL_SECONDS:
            raise AckTokenError("invalid token lifetime")
        if int(self._now()) > claims.exp:
            raise ExpiredTokenError("token expired")
        if not hmac.compare_digest(claims.alert_id, alert_id) or not hmac.compare_digest(claims.actor_id, actor_id):
            raise AckTokenError("token context mismatch")
        return claims

    def consume(self, token: str, alert_id: str, actor_id: str) -> AckClaims:
        claims = self.verify(token, alert_id, actor_id)
        if claims.nonce in self._consumed_nonces:
            raise ReplayTokenError("token already consumed")
        self._consumed_nonces.add(claims.nonce)
        return claims
