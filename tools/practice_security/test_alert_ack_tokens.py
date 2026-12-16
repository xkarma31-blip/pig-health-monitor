"""Behavior tests for PigPulse alert acknowledgement tokens."""
from __future__ import annotations

import base64
import json
import unittest

from alert_ack_tokens import (
    AckTokenError,
    AckTokenService,
    ExpiredTokenError,
    ReplayTokenError,
)


SECRET = b"P" * 32


class AlertAckTokenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = AckTokenService(SECRET, now=lambda: 1_700_000_000)

    def test_issued_token_verifies_for_its_alert_and_operator(self) -> None:
        token = self.service.issue("alert-thermal-001", "vet-kharl", ttl_seconds=300)

        claims = self.service.verify(token, "alert-thermal-001", "vet-kharl")

        self.assertEqual(claims.alert_id, "alert-thermal-001")
        self.assertEqual(claims.actor_id, "vet-kharl")
        self.assertEqual(claims.exp, 1_700_000_300)

    def test_tampering_with_payload_is_rejected(self) -> None:
        token = self.service.issue("alert-cough-001", "vet-kharl", ttl_seconds=300)
        payload, signature = token.split(".")
        decoded = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        decoded["actor_id"] = "attacker"
        forged_payload = base64.urlsafe_b64encode(
            json.dumps(decoded, sort_keys=True, separators=(",", ":")).encode()
        ).rstrip(b"=").decode()

        with self.assertRaises(AckTokenError):
            self.service.verify(forged_payload + "." + signature, "alert-cough-001", "attacker")

    def test_expired_token_is_rejected(self) -> None:
        token = self.service.issue("alert-fever-001", "vet-kharl", ttl_seconds=60)
        expired_service = AckTokenService(SECRET, now=lambda: 1_700_000_061)

        with self.assertRaises(ExpiredTokenError):
            expired_service.verify(token, "alert-fever-001", "vet-kharl")

    def test_token_cannot_be_used_for_a_different_alert_or_operator(self) -> None:
        token = self.service.issue("alert-fever-002", "vet-kharl", ttl_seconds=300)

        with self.assertRaises(AckTokenError):
            self.service.verify(token, "alert-fever-003", "vet-kharl")
        with self.assertRaises(AckTokenError):
            self.service.verify(token, "alert-fever-002", "vet-other")

    def test_consumed_token_cannot_be_replayed(self) -> None:
        token = self.service.issue("alert-fever-004", "vet-kharl", ttl_seconds=300)
        self.service.consume(token, "alert-fever-004", "vet-kharl")

        with self.assertRaises(ReplayTokenError):
            self.service.consume(token, "alert-fever-004", "vet-kharl")

    def test_oversized_ttl_and_invalid_identifiers_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.service.issue("alert-fever-005", "vet-kharl", ttl_seconds=901)
        with self.assertRaises(ValueError):
            self.service.issue("alert fever 005", "vet-kharl", ttl_seconds=300)


if __name__ == "__main__":
    unittest.main(verbosity=2)
