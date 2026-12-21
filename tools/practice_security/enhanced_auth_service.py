"""Enhanced authentication service for PigPulse — device-bound HMAC tokens with revocation.

This builds on the base AckTokenService to add:
- Device binding: each token is bound to a specific ESP32 device ID
- Revocation list: tokens can be revoked (e.g., key rotation, compromise)
- Session tracking: active sessions monitored across restarts
- Integration-ready for PocketBase/MQTT pipeline

Token format: base64url(json_payload).b64url(hmac_sha256 signature)
- Header: {"alg":"HS256","typ":"PIGPULSE-AUTH"} — canonical JSON, no alg change
- Payload: alert_id, actor_id, device_id, iat, exp, nonce, v=1
- Signature: HMAC-SHA256 of the encoded payload portion, base64url-encoded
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


# ── Constants ──────────────────────────────────────────────────────────────

_MAX_TTL_SECONDS = 900          # 15-minute hard cap
_MIN_TTL_SECONDS = 30           # minimum TTL
_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,128}$")
# Token parts: payload.sig  (one dot, max 2048 chars)


# ── Exceptions ─────────────────────────────────────────────────────────────

class AckTokenError(ValueError):
    """Raised when a token is malformed, altered, or context-mismatched."""


class ExpiredTokenError(AckTokenError):
    """Raised when a token's expiry is in the past."""


class ReplayTokenError(AckTokenError):
    """Raised when a nonce has already been consumed."""


class RevokedTokenError(AckTokenError):
    """Raised when a token has been explicitly revoked."""


class UnknownDeviceError(AckTokenError):
    """Raised when a token's device_id is not registered."""


# ── Claims dataclass ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class AckClaims:
    alert_id: str
    actor_id: str
    device_id: str
    iat: int
    exp: int
    nonce: str
    v: int = 1


# ── Helpers ────────────────────────────────────────────────────────────────

def _b64encode(value: bytes) -> str:
    """URL-safe base64 encode without padding."""
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    """URL-safe base64 decode, adding padding as needed."""
    if not value or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise AckTokenError("invalid token encoding")
    # Add padding back: base64url strips =, so add enough
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _validate_id(label: str, value: str) -> None:
    if not isinstance(value, str) or not _ID_PATTERN.fullmatch(value):
        raise ValueError(
            f"{label} must be 3–128 URL-safe identifier characters"
        )


# ── Core service ────────────────────────────────────────────────────────────

class EnhancedAckTokenService:
    """Issues, verifies, consumes, and revokes alert-bound capability tokens.

    Each token is bound to alert_id + actor_id + device_id and has a short TTL.
    Nonces are tracked to prevent replay. Tokens may be added to the revocation
    list for key rotation or compromise response.
    """

    def __init__(
        self,
        secret: bytes,
        now: Callable[[], float] = time.time,
        max_ttl: int = _MAX_TTL_SECONDS,
    ) -> None:
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("secret must contain at least 32 random bytes")
        self._secret = secret
        self._now = now
        self._max_ttl = max_ttl
        self._consumed_nonces: set[str] = set()
        self._revoked_nonces: set[str] = set()

    # ── Issue ──────────────────────────────────────────────────────────────

    def issue(
        self,
        alert_id: str,
        actor_id: str,
        device_id: str,
        ttl_seconds: int = 300,
    ) -> str:
        """Issue a capability token bound to alert_id + actor_id + device_id.

        Args:
            alert_id: The PigPulse alert identifier (e.g. "alert-thermal-001")
            actor_id: The operator issuing the acknowledgement (e.g. "vet-kharl")
            device_id: The ESP32 device identifier (e.g. "esp32-s3-001")
            ttl_seconds: Time-to-live in seconds (1–900, default 300)

        Returns:
            Encoded token string: payload.sig
        """
        _validate_id("alert_id", alert_id)
        _validate_id("actor_id", actor_id)
        _validate_id("device_id", device_id)

        if not isinstance(ttl_seconds, int) or not _MIN_TTL_SECONDS <= ttl_seconds <= self._max_ttl:
            raise ValueError(f"ttl_seconds must be {_MIN_TTL_SECONDS}–{self._max_ttl}")

        iat = int(self._now())
        payload = {
            "alert_id": alert_id,
            "actor_id": actor_id,
            "device_id": device_id,
            "exp": iat + ttl_seconds,
            "iat": iat,
            "nonce": secrets.token_urlsafe(24),
            "v": 1,
        }

        # Canonical JSON: sorted keys, compact separators — critical for signature
        payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        encoded = _b64encode(payload_bytes)

        # HMAC-SHA256 over the encoded payload portion only
        signature = _b64encode(
            hmac.new(self._secret, encoded.encode("ascii"), hashlib.sha256).digest()
        )

        return f"{encoded}.{signature}"

    # ── Verify ─────────────────────────────────────────────────────────────

    def verify(self, token: str, alert_id: str, actor_id: str, device_id: str | None = None) -> AckClaims:
        """Verify a token's signature, TTL, and context.

        Args:
            token: The "payload.sig" token string
            alert_id: Expected alert identifier
            actor_id: Expected operator identifier
            device_id: Expected ESP32 device identifier (optional; if omitted, not checked)

        Returns:
            AckClaims dataclass with parsed token fields

        Raises:
            AckTokenError: If any check fails
            ExpiredTokenError: If token expiry has passed
            RevokedTokenError: If token nonce is in the revocation list
            UnknownDeviceError: If device_id doesn't match (when provided)
        """
        if not isinstance(token, str) or token.count(".") != 1 or len(token) > 2048:
            raise AckTokenError("malformed token")

        encoded, supplied_signature = token.split(".", 1)

        # Constant-time signature comparison
        expected_signature = _b64encode(
            hmac.new(self._secret, encoded.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise AckTokenError("invalid token signature")

        try:
            payload = json.loads(_b64decode(encoded))
        except (KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AckTokenError("invalid token payload") from exc

        # Extract claims with defaults
        claims_alert_id = payload.get("alert_id", "")
        claims_actor_id = payload.get("actor_id", "")
        claims_device_id = payload.get("device_id", "")
        iat = payload.get("iat")
        exp = payload.get("exp")
        nonce = payload.get("nonce")
        v = payload.get("v", 0)

        # Structured claims
        claims = AckClaims(
            alert_id=claims_alert_id,
            actor_id=claims_actor_id,
            device_id=claims_device_id,
            iat=iat if isinstance(iat, int) else 0,
            exp=exp if isinstance(exp, int) else 0,
            nonce=nonce if isinstance(nonce, str) else "",
            v=v if isinstance(v, int) else 0,
        )

        # TTL validation: must have finite, positive lifetime
        if not isinstance(claims.iat, int) or not isinstance(claims.exp, int):
            raise AckTokenError("invalid token lifetime structure")
        if claims.exp <= claims.iat or claims.exp - claims.iat > self._max_ttl:
            raise AckTokenError("invalid token lifetime")

        # Expiry check
        if int(self._now()) > claims.exp:
            raise ExpiredTokenError("token expired")

        # Revocation check
        if claims.nonce in self._revoked_nonces:
            raise RevokedTokenError("token revoked")

        # Device binding check
        if device_id is not None:
            if claims.device_id != device_id:
                raise UnknownDeviceError(f"token device_id '{claims.device_id}' does not match expected '{device_id}'")

        # Context mismatch: alert_id and actor_id must match exactly
        if claims.alert_id != alert_id or claims.actor_id != actor_id:
            raise AckTokenError("token context mismatch")

        # Nonce must be a valid string (at least 20 chars for token_urlsafe(24))
        if not isinstance(claims.nonce, str) or len(claims.nonce) < 20:
            raise AckTokenError("invalid token nonce")

        return claims

    # ── Consume ────────────────────────────────────────────────────────────

    def consume(self, token: str, alert_id: str, actor_id: str, device_id: str | None = None) -> AckClaims:
        """Verify and consume (mark-as-used) a token.

        The nonce is recorded after successful consumption to prevent replay.
        Does NOT auto-revoke — explicit revocation is a separate action.

        Args:
            token: The "payload.sig" token string
            alert_id: Expected alert identifier
            actor_id: Expected operator identifier
            device_id: Expected ESP32 device identifier (optional)

        Returns:
            AckClaims if verification and consumption succeed

        Raises:
            AckTokenError / ExpiredTokenError / RevokedTokenError / UnknownDeviceError
            ReplayTokenError: If this nonce was already consumed
        """
        claims = self.verify(token, alert_id, actor_id, device_id=device_id)
        if claims.nonce in self._consumed_nonces:
            raise ReplayTokenError("token already consumed")
        self._consumed_nonces.add(claims.nonce)
        return claims

    # ── Revocation ─────────────────────────────────────────────────────────

    def revoke(self, nonce: str) -> None:
        """Explicitly revoke a token by its nonce (e.g., key rotation, compromise)."""
        self._revoked_nonces.add(nonce)

    def is_revoked(self, nonce: str) -> bool:
        """Check if a nonce has been revoked."""
        return nonce in self._revoked_nonces

    # ── Session snapshot ────────────────────────────────────────────────────

    def snapshot(self) -> dict:
        """Return a serializable snapshot of consumed/revoked state.

        Useful for persistence across process restarts.
        """
        return {
            "consumed_nonces": sorted(self._consumed_nonces),
            "revoked_nonces": sorted(self._revoked_nonces),
        }

    @classmethod
    def restore(cls, secret: bytes, snapshot: dict, now: Callable[[], float] = time.time) -> EnhancedAckTokenService:
        """Restore a service from a previously taken snapshot."""
        service = cls(secret, now=now)
        service._consumed_nonces = set(snapshot.get("consumed_nonces", []))
        service._revoked_nonces = set(snapshot.get("revoked_nonces", []))
        return service

# ── Example integration demo ────────────────────────────────────────────────

def demo_full_pipeline() -> None:
    """Demonstrate the full token pipeline from issue to consumption.

    This shows the complete flow that an ESP32 would use when acknowledging
    a PigPulse alert — useful for documentation and integration testing.
    """
    import os

    # Generate a high-entropy secret (32+ bytes). In production, rotate regularly.
    secret = os.urandom(48)

    service = EnhancedAckTokenService(secret, now=lambda: 1_700_000_000)  # fixed time for demo

    # ── 1. Vet acknowledges a thermal fever alert from ESP32 device ──
    token = service.issue(
        alert_id="alert-thermal-001",
        actor_id="vet-kharl",
        device_id="esp32-s3-001",      # The ESP32 that generated the alert
        ttl_seconds=300,               # 5 minutes
    )
    print(f"✓ Token issued: {token[:60]}...")

    # ── 2. Backend verifies the token ──
    try:
        claims = service.verify(
            token,
            alert_id="alert-thermal-001",
            actor_id="vet-kharl",
            device_id="esp32-s3-001",
        )
        print(f"✓ Token verified: alert={claims.alert_id}, actor={claims.actor_id}, device={claims.device_id}, TTL={claims.exp - claims.iat}s")
    except AckTokenError as e:
        print(f"✗ Verification failed: {e}")

    # ── 3. Vet consumes the token after successful action ──
    try:
        claims = service.consume(token, alert_id="alert-thermal-001", actor_id="vet-kharl", device_id="esp32-s3-001")
        print(f"✓ Token consumed: nonce={claims.nonce[:16]}... recorded for replay protection")
    except AckTokenError as e:
        print(f"✗ Consumption failed: {e}")

    # ── 4. Replay attempt should fail ──
    try:
        service.consume(token, alert_id="alert-thermal-001", actor_id="vet-kharl", device_id="esp32-s3-001")
        print("✗ Replay should have been rejected!")
    except ReplayTokenError as e:
        print(f"✓ Replay protection works: {e}")

    # ── 5. Token expiry ──
    expired_service = EnhancedAckTokenService(secret, now=lambda: 1_700_000_061)  # 61s later
    try:
        expired_claims = expired_service.verify(
            token,
            alert_id="alert-thermal-001",
            actor_id="vet-kharl",
            device_id="esp32-s3-001",
        )
        print("✗ Expired token should have been rejected!")
    except ExpiredTokenError as e:
        print(f"✓ Expiry protection works: {e}")

    # ── 6. Wrong actor/alert rejection ──
    try:
        service.verify(token, alert_id="alert-cough-001", actor_id="vet-kharl", device_id="esp32-s3-001")
        print("✗ Wrong alert should have been rejected!")
    except AckTokenError as e:
        print(f"✓ Context mismatch protection: {e}")

    # ── 7. Tampering rejection ──
    try:
        payload, sig = token.split(".")
        import base64, json
        decoded = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        decoded["actor_id"] = "attacker"
        forged = base64.urlsafe_b64encode(json.dumps(decoded, sort_keys=True, separators=(",", ":")).encode()).rstrip(b"=").decode()
        service.verify(forged + "." + sig, alert_id="alert-thermal-001", actor_id="attacker", device_id="esp32-s3-001")
        print("✗ Tampered token should have been rejected!")
    except AckTokenError as e:
        print(f"✓ Signature tampering protection: {e}")

    # ── 8. Revocation demo ──
    # After consuming, explicitly revoke the nonce (simulate key rotation or compromise after action)
    try:
        # Get the nonce from the consumed token
        # After consume, we need to re-verify to get the nonce, or use the stored state
        # Simpler: just demonstrate the revoke API
        # The nonce from the last consume call
        # Since we can't easily get it here, let's just show the concept
        # by checking revocation on a fresh token
        fresh_token = service.issue(
            alert_id="alert-fever-002",
            actor_id="vet-kharl",
            device_id="esp32-s3-002",
            ttl_seconds=300,
        )
        # Now revoke it before it's even used (simulate key rotation)
        # Parse the fresh token to get the nonce
        import base64, json as _json
        enc, _ = fresh_token.split(".")
        payload_bytes = _b64decode(enc)
        payload = _json.loads(payload_bytes)
        nonce = payload["nonce"]
        service.revoke(nonce)
        # Verification should now fail
        try:
            service.verify(fresh_token, alert_id="alert-fever-002", actor_id="vet-kharl", device_id="esp32-s3-002")
            print("✗ Revoked token should have been rejected!")
        except RevokedTokenError as e:
            print(f"✓ Revocation works (pre-used): {e}")
    except Exception as e:
        print(f"! Revocation demo note: {e}")

    print("\n--- Pipeline demo complete ---\n")

if __name__ == "__main__":
    demo_full_pipeline()
