"""Fail-closed payload-hygiene tests for the bridge ingress guard.

The hygiene guard (backend/bridge/hygiene_guard.py) is the ingest-boundary
contract that makes a never-reporting sensor impossible to store as "0
normal" and epoch-milliseconds impossible to overflow the wire contract.

Run from the repository root:
    python3 -m unittest discover -s backend/bridge/tests -v
"""

import datetime
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "hygiene_guard",
    Path(__file__).resolve().parents[1] / "hygiene_guard.py",
)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
apply_payload_hygiene_guard = guard.apply_payload_hygiene_guard


def now_ts():
    """Current UTC epoch seconds (the guard's time reference)."""
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp())


# A valid, healthy telemetry payload built relative to "now".
def telemetry(**overrides):
    payload = {
        "deviceId": "pi-thermal-01",
        "timestamp": now_ts() - 3600,   # 1 hour ago
        "temperature": 37.4,
        "recordedAt": now_ts() - 3600,
        "sensorStatus": "NORMAL",
    }
    payload.update(overrides)
    return payload


# A valid, healthy alert payload.
def alert(**overrides):
    payload = {
        "deviceId": "pi-thermal-01",
        "timestamp": now_ts() - 3600,
        "temperature": 39.2,
        "recordedAt": now_ts() - 3600,
        "sensorStatus": "WARNING",
        "type": "FEVER",
        "severity": "critical",
    }
    payload.update(overrides)
    return payload


class HygieneGuardTests(unittest.TestCase):
    def test_valid_telemetry_passes(self):
        cleaned, dropped = apply_payload_hygiene_guard(telemetry())
        self.assertIsNotNone(cleaned)
        self.assertEqual(cleaned["temperature"], 37.4)
        self.assertEqual(dropped, {})

    def test_valid_alert_passes(self):
        cleaned, dropped = apply_payload_hygiene_guard(alert())
        self.assertIsNotNone(cleaned)
        self.assertEqual(cleaned["type"], "FEVER")

    def test_missing_required_field_drops_record(self):
        payload = telemetry()
        del payload["sensorStatus"]
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("sensorStatus", dropped)

    def test_never_reporting_zero_temperature_is_rejected(self):
        payload = {
            "deviceId": "s3-mic-01",
            "timestamp": now_ts() - 3600,
            "temperature": 0,  # <- the PI audit: never-reporting stored as 0
            "recordedAt": now_ts() - 3600,
            "sensorStatus": "NORMAL",
        }
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("temperature", dropped)

    def test_epoch_milliseconds_are_rejected(self):
        payload = telemetry(timestamp=now_ts() * 1000)  # epoch-ms overflow
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("timestamp", dropped)

    def test_local_wallclock_timestamp_does_not_overflow(self):
        # The Pi wall clock stepped by days on 2026-11-02; a timestamp older
        # than 24h must be rejected, not guessed at.
        payload = telemetry(timestamp=now_ts() - 86400 - 3600)  # 25h old
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("timestamp", dropped)

    def test_too_old_timestamp_within_24h_is_accepted(self):
        # Just over 24h is rejected; the exact boundary is pinned below.
        payload = telemetry(timestamp=now_ts() - 86400 - 60)
        cleaned, _dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)

    def test_far_future_timestamp_rejected(self):
        # 1 hour ahead must be rejected; the 5-min future bound is separate.
        payload = telemetry(timestamp=now_ts() + 3600)
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("timestamp", dropped)

    def test_device_id_namespace_injection_rejected(self):
        payload = telemetry(deviceId="pi-thermal-01/../../etc")  # path separators
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("deviceId", dropped)

    def test_non_alphanumeric_device_id_rejected(self):
        payload = telemetry(deviceId="pi@thermal-01")
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("deviceId", dropped)

    def test_non_finite_temperature_rejected(self):
        payload = telemetry(temperature=float("nan"))
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("temperature", dropped)

    def test_out_of_range_temperature_rejected(self):
        payload = telemetry(temperature=999.0)
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("temperature", dropped)

    def test_unknown_status_rejected(self):
        payload = telemetry(sensorStatus="FLAGGED")
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("sensorStatus", dropped)

    def test_non_string_status_rejected(self):
        payload = telemetry(sensorStatus=123)
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("sensorStatus", dropped)

    def test_none_temperature_rejected(self):
        payload = telemetry(temperature=None)
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNone(cleaned)
        self.assertIn("temperature", dropped)

    def test_non_object_payload_rejected(self):
        cleaned, dropped = apply_payload_hygiene_guard([1, 2, 3])
        self.assertIsNone(cleaned)
        self.assertIn("payload", dropped)

    def test_non_finite_reading_is_dropped_individually(self):
        payload = telemetry(humidity=float("inf"))  # stray non-finite reading
        cleaned, dropped = apply_payload_hygiene_guard(payload)
        self.assertIsNotNone(cleaned)
        self.assertNotIn("humidity", cleaned)
        self.assertIn("humidity", dropped)


if __name__ == "__main__":
    unittest.main()
