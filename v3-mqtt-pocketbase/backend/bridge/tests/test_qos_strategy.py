#!/usr/bin/env python3
"""Unit tests for qos_strategy.py — MQTT QoS policy for PigPulse ingestion."""

import os
import sys
import unittest

# Resolve the sibling module directory (backend/bridge) regardless of CWD.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qos_strategy import (  # noqa: E402
    DEFAULT_POLICY,
    QoS,
    get_qos,
    validate_policy_for_telemetry,
    RESTRICTED_QOS,
)


class TestQoSEnum(unittest.TestCase):
    def test_qos_values(self):
        self.assertEqual(QoS.AT_MOST_ONCE.value, 0)
        self.assertEqual(QoS.AT_LEAST_ONCE.value, 1)
        self.assertEqual(QoS.EXACTLY_ONCE.value, 2)

    def test_restricted_set(self):
        self.assertEqual(
            RESTRICTED_QOS,
            {"alert", "status", "heartbeat", "command"}
        )


class TestGetQoS(unittest.TestCase):
    def test_telemetry_gets_qos0(self):
        self.assertEqual(get_qos("telemetry"), QoS.AT_MOST_ONCE)

    def test_alert_gets_qos1(self):
        self.assertEqual(get_qos("alert"), QoS.AT_LEAST_ONCE)

    def test_command_gets_qos1(self):
        self.assertEqual(get_qos("command"), QoS.AT_LEAST_ONCE)

    def test_unknown_type_raises(self):
        with self.assertRaises(KeyError):
            get_qos("unknown_type")


class TestRestrictedPolicy(unittest.TestCase):
    """Fail-closed: restricted message types must never be QoS 0."""

    def test_default_policy_valid(self):
        validate_policy_for_telemetry(DEFAULT_POLICY)

    def test_restricted_type_qos0_raises(self):
        bad = dict(DEFAULT_POLICY)
        bad["alert"] = QoS.AT_MOST_ONCE
        with self.assertRaises(ValueError):
            validate_policy_for_telemetry(bad)

    def test_restricted_type_qos_none_raises(self):
        bad = dict(DEFAULT_POLICY)
        bad["status"] = None  # type: ignore[assignment]
        with self.assertRaises(ValueError):
            validate_policy_for_telemetry(bad)

    def test_non_restricted_type_qos0_allowed(self):
        # telemetry is high-rate replaceable -> QoS 0 is intentional.
        self.assertEqual(get_qos("telemetry"), QoS.AT_MOST_ONCE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
