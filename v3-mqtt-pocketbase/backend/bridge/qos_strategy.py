#!/usr/bin/env python3
"""MQTT QoS strategy for the PigPulse edge-to-bridge telemetry path.

Research basis (MQTT Essentials, EMQX, HiveMQ QoS guides 2025-2026):

  QoS 0 ("at most once")  - fire-and-forget. Lowest overhead, highest
    throughput. Good for high-frequency, replaceable readings where one lost
    sample is acceptable because the next sample replaces it (temperature
    roll-off, audio frame loss). Ideal for the 10-50 Hz sensor telemetry
    stream.

  QoS 1 ("at least once") - acknowledged delivery. Guarantees every message
    arrives, but may duplicate on reconnect or PUBACK timeout. Standard
    choice for general IoT telemetry: important enough to acknowledge, but
    duplicates are tolerable if the receiver is idempotent.

  QoS 2 ("exactly once")  - four-packet handshake (PUBLISH, PUBREC, PUBREL,
    PUBCOMP). Highest overhead, lowest throughput. Reserved for commands and
    batch records where a duplicate is worse than a delay.

PigPulse policy:
  - High-frequency telemetry (audio/thermal frame): QoS 0. Readings are
    replaceable; throughput and battery life matter more than one lost
    sample.
  - Status, alert, heartbeat, command: QoS 1. Guaranteed delivery, and the
    receiver's dedup cache (message_dedup.py) makes duplicates harmless.
  - Commands / configuration: QoS 1 (or QoS 2 for critical control paths).

The MQTT DUP flag is a protocol retransmit indicator, NOT a business-level
deduplication key. Downstream the bridge must therefore be idempotent:
the ingest layer carries application-level deduplication (see
message_dedup.py).
"""

from __future__ import annotations

from enum import Enum
from typing import Dict


class QoS(Enum):
    """MQTT quality-of-service delivery guarantee."""

    AT_MOST_ONCE = 0
    """Fire-and-forget. No acknowledgment. Lost messages are not retried."""

    AT_LEAST_ONCE = 1
    """Acknowledged. Retransmitted until PUBACK. Duplicates possible."""

    EXACTLY_ONCE = 2
    """Four-packet handshake. No duplicates, highest overhead."""


# Message-type -> QoS policy mapping. Tighten this per hardware revision.
DEFAULT_POLICY: Dict[str, QoS] = {
    # High-frequency telemetry: replaceable readings -> fire-and-forget.
    "telemetry": QoS.AT_MOST_ONCE,
    "audio_frame": QoS.AT_MOST_ONCE,
    "thermal_frame": QoS.AT_MOST_ONCE,
    "status": QoS.AT_LEAST_ONCE,
    "alert": QoS.AT_LEAST_ONCE,
    "heartbeat": QoS.AT_LEAST_ONCE,
    "command": QoS.AT_LEAST_ONCE,
    "config": QoS.AT_LEAST_ONCE,
}

# Guard: no message type may silently fall back to QoS 0 without an explicit
# policy. Raises on unknown keys so a typo does not silently downgrade.
def get_qos(message_type: str, policy: Dict[str, QoS] | None = None) -> QoS:
    """Return the QoS for a message type, or the default if unspecified."""
    if policy is None:
        policy = DEFAULT_POLICY
    if message_type not in policy:
        raise KeyError(
            f"no QoS policy for '{message_type}'; "
            f"add it to DEFAULT_POLICY before using"
        )
    return policy[message_type]


# Guardrail: QoS 0 must never be used for alerting/status. Those paths are
# explicitly excluded by type (status/alert/heartbeat/command).
RESTRICTED_QOS = frozenset({"alert", "status", "heartbeat", "command"})


def validate_policy_for_telemetry(policy: Dict[str, QoS]) -> None:
    """Fail closed: no restricted message type may be granted QoS 0.

    Fail-closed: a None value (e.g. from a bad config merge) is a policy
    defect and must raise, not silently return a falsy value.
    """
    for msg_type, qos in policy.items():
        if msg_type in RESTRICTED_QOS:
            if qos is None or qos is QoS.AT_MOST_ONCE:
                got = qos.name if qos is not None else 'None'
                raise ValueError(
                    f"policy error: '{msg_type}' is restricted to QoS >= 1, got {got}"
                )
