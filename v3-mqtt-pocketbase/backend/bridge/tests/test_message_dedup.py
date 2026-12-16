#!/usr/bin/env python3
"""Integration test: QoS strategy + message dedup in the bridge ingress path.

Simulates the bridge receiving MQTT telemetry and exercising both the QoS
policy (fail-closed) and the application-level deduplication cache.

Scenario:
  1. Bridge reads the MQTT message's QoS from the edge.
  2. Bridge selects an ingest policy: telemetry -> fire-and-forget,
     alert/status -> acknowledged (dup-tolerant).
  3. Bridge applies the application-level dedup cache (60 s hold window).
  4. First occurrence -> register and persist.
  5. Duplicate retransmission -> immediately drop.

Message ID contract:
  "{message_type}:{device_id}:{sequence}" — stable per measurement, so a
  telemetry sample and an alert at the same sequence are NOT the same entry.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from message_dedup import MessageDedup, DeduplicationError  # noqa: E402
from qos_strategy import (  # noqa: E402
    DEFAULT_POLICY,
    QoS,
    get_qos,
    validate_policy_for_telemetry,
    RESTRICTED_QOS,
)


def _sim(msg_type: str, device_id: str, seq: int, temperature: float) -> dict:
    return {
        "message_id": f"{msg_type}:{device_id}:{seq}",
        "message_type": msg_type,
        "device_id": device_id,
        "temperature": temperature,
        "sequence": seq,
    }


class TestQoSPolicy(unittest.TestCase):
    def test_telemetry_is_qos0(self):
        self.assertEqual(get_qos("telemetry"), DEFAULT_POLICY["telemetry"])

    def test_alert_is_qos1(self):
        self.assertEqual(get_qos("alert"), DEFAULT_POLICY["alert"])

    def test_command_is_qos1(self):
        self.assertEqual(get_qos("command"), DEFAULT_POLICY["command"])

    def test_unknown_type_raises(self):
        with self.assertRaises(KeyError):
            get_qos("unknown_type")

    def test_default_policy_validation(self):
        validate_policy_for_telemetry(DEFAULT_POLICY)

    def test_restricted_type_with_qos0_raises(self):
        bad = dict(DEFAULT_POLICY)
        bad["alert"] = QoS.AT_MOST_ONCE
        with self.assertRaises(ValueError):
            validate_policy_for_telemetry(bad)

    def test_non_restricted_type_qos0_allowed(self):
        # telemetry is high-rate replaceable -> QoS 0 is intentional.
        self.assertEqual(get_qos("telemetry"), QoS.AT_MOST_ONCE)


class TestDedupCacheLifecycle(unittest.TestCase):
    def setUp(self):
        self.dedup = MessageDedup(max_entries=4096, hold_period=60.0)

    def test_first_occurrence_not_duplicate(self):
        msg = _sim("telemetry", "pi-thermal-01", 7, 38.6)
        self.assertFalse(self.dedup.is_duplicate(msg["message_id"]))

    def test_registered_message_is_duplicate(self):
        msg = _sim("telemetry", "pi-thermal-01", 8, 38.6)
        self.dedup.register(msg["message_id"])
        self.assertTrue(self.dedup.is_duplicate(msg["message_id"]))

    def test_retransmission_dropped(self):
        msg = _sim("telemetry", "pi-thermal-01", 9, 38.6)
        self.dedup.register(msg["message_id"])
        self.assertTrue(self.dedup.is_duplicate(msg["message_id"]))

    def test_size_increments_on_register(self):
        msg = _sim("telemetry", "pi-thermal-01", 10, 38.6)
        self.dedup.register(msg["message_id"])
        self.assertEqual(self.dedup.size(), 1)

    def test_reset_clears_cache(self):
        msg = _sim("telemetry", "pi-thermal-01", 11, 38.6)
        self.dedup.register(msg["message_id"])
        self.dedup.reset()
        self.assertFalse(self.dedup.is_duplicate(msg["message_id"]))
        self.assertEqual(self.dedup.size(), 0)

    def test_oldest_entry_retrieval(self):
        msg1 = _sim("telemetry", "pi-thermal-01", 12, 38.6)
        msg2 = _sim("telemetry", "pi-thermal-01", 13, 38.6)
        self.dedup.register(msg1["message_id"])
        self.dedup.register(msg2["message_id"])
        self.assertEqual(self.dedup.oldest_entry(), msg1["message_id"])

    def test_max_entries_enforced(self):
        ded = MessageDedup(max_entries=2, hold_period=60.0)
        for i in range(3):
            ded.register(f"telemetry:pi-thermal-01:{i}")
        # LRU eviction dropped the oldest (i=0); i=1 and i=2 remain.
        self.assertTrue(ded.is_duplicate("telemetry:pi-thermal-01:1"))
        self.assertTrue(ded.is_duplicate("telemetry:pi-thermal-01:2"))
        self.assertFalse(ded.is_duplicate("telemetry:pi-thermal-01:0"))

    def test_single_message_id_allowed(self):
        dedup = MessageDedup(max_entries=1, hold_period=60.0)
        dedup.register("telemetry:pi-thermal-01:1")
        self.assertTrue(dedup.is_duplicate("telemetry:pi-thermal-01:1"))
        dedup.register("telemetry:pi-thermal-01:2")
        # evicted the first, so the second is now the only entry
        self.assertFalse(dedup.is_duplicate("telemetry:pi-thermal-01:1"))
        self.assertTrue(dedup.is_duplicate("telemetry:pi-thermal-01:2"))


class TestBridgeIngestPipeline(unittest.TestCase):
    def setUp(self):
        self.dedup = MessageDedup(max_entries=4096, hold_period=60.0)

    def test_valid_telemetry_passes_dedup(self):
        payload = _sim("telemetry", "pi-thermal-01", 21, 38.6)
        payload, dropped = _ingest_dedup(self.dedup, "telemetry", payload)
        self.assertIsNotNone(payload)
        self.assertEqual(dropped, {})

    def test_valid_alert_passes_dedup(self):
        payload = _sim("alert", "pi-thermal-01", 22, 39.2)
        payload, dropped = _ingest_dedup(self.dedup, "alert", payload)
        self.assertIsNotNone(payload)
        self.assertEqual(dropped, {})

    def test_duplicate_telemetry_dropped(self):
        msg = _sim("telemetry", "pi-thermal-01", 23, 38.6)
        self.dedup.register(msg["message_id"])
        payload, dropped = _ingest_dedup(self.dedup, "telemetry", msg)
        self.assertIsNone(payload)
        self.assertEqual(dropped.get("message_id"), "duplicate")

    def test_duplicate_alert_dropped(self):
        msg = _sim("alert", "pi-thermal-01", 24, 39.2)
        self.dedup.register(msg["message_id"])
        payload, dropped = _ingest_dedup(self.dedup, "alert", msg)
        self.assertIsNone(payload)
        self.assertEqual(dropped.get("message_type"), "alert")


def _ingest_dedup(dedup: MessageDedup, msg_type: str, payload: dict):
    """Mirror the bridge's dispatch: telemetry and alerts pass the dedup gate."""
    if msg_type not in ("telemetry", "alerts", "alert"):
        return payload, {}
        return payload, {}
    if not isinstance(payload, dict):
        return payload, {}
    message_id = payload.get("message_id")
    if not isinstance(message_id, str) or not message_id:
        return payload, {}
    if dedup.is_duplicate(message_id):
        return None, {"message_id": "duplicate", "message_type": msg_type}
    dedup.register(message_id)
    return payload, {}


if __name__ == "__main__":
    unittest.main(verbosity=2)
