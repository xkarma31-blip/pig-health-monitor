#!/usr/bin/env python3
"""Application-level deduplication for the PigPulse MQTT ingress.

Why this exists:
  MQTT QoS 1 guarantees delivery "at least once". After a reconnect, or if a
  PUBACK is lost, the broker redelivers the same message. The DUP flag on the
  MQTT packet is a protocol retransmit signal, not a business-level duplicate
  detector (HiveMQ, EMQX: 2025). Two logically-identical telemetry samples may
  arrive with different packet identifiers and still be duplicates.

  The bridge must therefore be idempotent at the application layer: the same
  measurement must never be written to PocketBase twice.

Cache design:
  - Key: message_id (stable per measurement at the edge, e.g.
    "{device_id}:{sequence_number}" or edge-generated UUIDv4)
  - HOLD_PERIOD: 60 s. Covers the MQTT reconnect + retransmission window
    (down to ~10 s on the edge, plus bridge processing). After 60 s, a
    legitimately repeated message is treated as a new reading.
  - Max entries: 65 536 (64 KiB of raw keys). Bounded memory, no eviction
    policy needed for typical bridge lifetimes.
  - Thread-safe via threading.RLock so the bridge event loop can call it
    from multiple callbacks concurrently.
  - Deterministic: repeated calls with the same key are safe to call at
    ingest time (early-exit on duplicate) vs at publish time (commit).

Usage at the bridge ingress:
    dedup = MessageDedup(hold_period=60.0)
    if dedup.is_duplicate(msg["message_id"]):
        log_and_drop(msg, "duplicate-before-hygiene")
    # ... normal hygiene guard + persist ...
    dedup.register(msg["message_id"])
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Dict, Optional

# Hold period (seconds): must be >= the MQTT reconnect + retransmission
# window on the edge. 60 s is conservative for the 1-10 s reconnect scenario.
DEFAULT_HOLD_PERIOD = 60.0

# Max cache entries: bounded memory, no per-message allocation.
DEFAULT_MAX_ENTRIES = 65_536


class DeduplicationError(Exception):
    """A message failed the deduplication contract."""


class MessageDedup:
    """In-memory deduplication cache for the edge-to-bridge MQTT path."""

    def __init__(
        self,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        hold_period: float = DEFAULT_HOLD_PERIOD,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        if hold_period < 1:
            raise ValueError("hold_period must be >= 1")
        self._max_entries = max_entries
        self._hold_period = hold_period
        self._cache: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.RLock()

    # -- internal helpers -----------------------------------------------------
    def _cleanup(self) -> None:
        now = time.monotonic()
        expired = [
            key for key, timestamp in self._cache.items()
            if now - timestamp > self._hold_period
        ]
        for key in expired:
            del self._cache[key]

    def is_duplicate(self, message_id: str) -> bool:
        """Return True if this message_id was already seen within the hold period."""
        if not isinstance(message_id, str) or not message_id:
            raise ValueError("message_id must be a non-empty string")
        with self._lock:
            self._cleanup()
            return message_id in self._cache

    def register(self, message_id: str) -> None:
        """Record a message as processed (call after successful persistence)."""
        if not isinstance(message_id, str) or not message_id:
            raise ValueError("message_id must be a non-empty string")
        with self._lock:
            self._cleanup()
            if len(self._cache) >= self._max_entries:
                # LRU eviction when the cache is full.
                oldest = next(iter(self._cache))
                del self._cache[oldest]
            self._cache[message_id] = time.monotonic()

    def reset(self) -> None:
        """Clear the cache (e.g. when a fresh bridge process starts)."""
        with self._lock:
            self._cache.clear()

    # -- introspection -------------------------------------------------------
    def size(self) -> int:
        with self._lock:
            return len(self._cache)

    def oldest_entry(self) -> Optional[str]:
        with self._lock:
            return next(iter(self._cache)) if self._cache else None
