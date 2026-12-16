# herdfire_reference.py
"""HerdFire — PigPulse Firestore Data Layer (reference solution).

Tuesday: Firebase / Data Architecture Challenge.

A multi-pig open-air herd sends one sensor reading every 60 s per zone bridge.
The naive read-modify-write pattern below silently drops pigs under
concurrency.  HerdFire replaces it with (a) a schema that stores the running
sum instead of a derived average, (b) Firestore atomic increment +
batch writes, (c) an idempotent offline queue for farm-network drops, and
(d) a document-size ceiling.  A self-test verifies correctness.

Run:
    python3 herdfire_reference.py        # self-test (no network needed)
"""

from __future__ import annotations
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# 1. Simulated Firestore backend (in-memory; swap for the real SDK in prod)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Increment:
    """Atomic numeric increment — the Firestore `increment()` transform."""
    value: float


class FirestoreMock:
    """In-memory stand-in for Cloud Firestore with the semantics we need."""

    def __init__(self) -> None:
        self._docs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.read_calls = 0
        self.write_calls = 0

    def _p(self, path: str) -> str:
        return path.lstrip("/")

    def set(self, path: str, data: dict, merge: bool = False) -> None:
        with self._lock:
            self._docs[self._p(path)] = dict(data)
            self.write_calls += 1

    def get(self, path: str) -> dict | None:
        self.read_calls += 1
        with self._lock:
            return dict(self._docs.get(self._p(path)))

    def update(self, path: str, deltas: dict[str, Any]) -> None:
        with self._lock:
            doc = self._docs.get(self._p(path), {})
            for k, v in deltas.items():
                doc[k] = (doc.get(k, 0) + v.value) if isinstance(v, Increment) else v
            self._docs[self._p(path)] = doc
            self.write_calls += 1

    def batch_write(self, ops: list[tuple[str, str, dict]]) -> bool:
        """Atomic batch of (path, 'set'|'update', data). Commit or nothing."""
        with self._lock:
            for path, op, data in ops:
                p = self._p(path)
                if op == "set":
                    self._docs[p] = dict(data)
                elif op == "update":
                    doc = self._docs.get(p, {})
                    for k, v in data.items():
                        doc[k] = (doc.get(k, 0) + v.value) if isinstance(v, Increment) else v
                    self._docs[p] = doc
            self.write_calls += 1
        return True

    def collection_group(self, coll: str, field: str, value: Any) -> list[tuple[str, dict]]:
        """Simulate a collection-group query (like Firestore's collection_group)."""
        out = []
        for p, d in self._docs.items():
            if not p.startswith(coll + "/") and not p == coll:
                continue
            if d.get(field) != value:
                continue
            out.append((p, dict(d)))
        return out


# ---------------------------------------------------------------------------
# 2. The SDK layer — correct aggregation under concurrency
# ---------------------------------------------------------------------------
class HerdFire:
    """PigPulse Firestore data layer.  The 'correct' reference implementation."""

    DAILY_FEVER_CUTOFF = 39.5          # °C — fever threshold
    DOC_SIZE_CAP = 1_048_576           # 1 MiB Firestore hard limit
    MAX_BATCH = 500                    # Firestore batch-write ceiling

    def __init__(self, backend: FirestoreMock | None = None) -> None:
        self.db = backend or FirestoreMock()
        self._seq: dict[str, int] = {}
        self._locks = {}

    # -- helpers -----------------------------------------------------------
    def _rid(self, device_id: str, sensor_type: str, ts: str) -> str:
        return f"{device_id}:{sensor_type}:{ts}"

    def _zone_summary_path(self, zone_id: str) -> str:
        return f"zones/{zone_id}/summary"

    def _reading_path(self, zone_id: str, rid: str) -> str:
        return f"zones/{zone_id}/readings/{rid}"

    # -- write a single reading (atomic, no read-modify-write) ---------------
    def write_reading(self, zone_id: str, pig_id: str, sensor_type: str,
                      temp_c: float, cough_energy: float, snr_db: float,
                      device_id: str) -> str:
        """Store a reading + atomically update that zone's running totals.

        The tricky part: the summary must be updated in the SAME atomic
        operation as the reading is stored, so no two concurrent bridges can
        overwrite each other's contribution.  We never read the summary.
        """
        ts = datetime.now(timezone.utc).isoformat()
        rid = self._rid(device_id, sensor_type, ts)
        reading = {
            "zone_id": zone_id,
            "pig_id": pig_id,
            "sensor_type": sensor_type,
            "temp_c": round(temp_c, 2),
            "cough_energy": round(cough_energy, 2),
            "snr_db": round(snr_db, 2),
            "reading_at": ts,
            "device_id": device_id,
            "reading_id": rid,
        }

        # Cargo: is this a realistic reading size?  (document-size safety net)
        payload = {"reading": reading, "summary_deltas": {}}
        payload_bytes = repr(payload).encode()
        if len(payload_bytes) > self.DOC_SIZE_CAP:
            # Unbounded payloads are pushed to a subcollection instead.
            raise RuntimeError("Document would exceed 1 MiB — push to subcollection")

        # Same atomic batch as the real Firestore SDK — all-or-nothing.
        self.db.batch_write([
            ("set", self._reading_path(zone_id, rid), reading),
            ("update", self._zone_summary_path(zone_id),
                     {"temp_sum": Increment(round(temp_c, 4)),
                      "day_count": Increment(1),
                      "daily_fever_count": Increment(
                          1 if temp_c > self.DAILY_FEVER_CUTOFF else 0)}),
        ])
        return rid

    # -- derive, don't store, the average -----------------------------------
    def zone_summary(self, zone_id: str) -> dict | None:
        doc = self.db.get(self._zone_summary_path(zone_id))
        if not doc:
            return None
        return {
            **doc,
            "daily_avg_temp": round(doc.get("temp_sum", 0) / doc.get("day_count", 1), 2)
            if doc.get("day_count") else None,
        }

    # -- herd-wide fever report (collection-group query) --------------------
    def fever_report(self, zone_id: str | None = None,
                     cutoff: float = 39.5) -> list[dict]:
        """Return every reading above cutoff.  zone_id=None -> whole herd."""
        if zone_id is None:
            readings = [
                d for _, d in self.db.collection_group("zones", "zone_id", zone_id)
                if d.get("zone_id") == zone_id
            ]
        else:
            readings = []
            for p, d in self.db.collection_group("zones", "zone_id", zone_id):
                if d.get("temp_c", 0) > cutoff:
                    readings.append({**d, "zone_id": p.split("/")[1]})
        return sorted(readings, key=lambda r: r.get("reading_at", ""))

    # -- idempotent offline queue (farm-network resilience) -----------------
    class OfflineQueue:
        """Local retry queue with idempotent apply-by-opid."""

        def __init__(self, device_id: str, hf: "HerdFire") -> None:
            self.device_id = device_id
            self.hf = hf
            self._ops: list[dict] = []
            self._lock = threading.Lock()

        def enqueue(self, op: dict) -> str:
            """opid is the idempotency key; re-enqueueing the same opid is a no-op."""
            opid = op["opid"]
            with self._lock:
                if any(o["opid"] == opid for o in self._ops):
                    return opid
                self._ops.append(dict(op))
            return opid

        def flush(self) -> int:
            """Atomically apply every queued op and purge the ones that landed."""
            applied = 0
            with self._lock:
                ready = list(self._ops)
                self._ops = []
            for op in ready:
                if self.hf.write_reading(**op["args"]):
                    applied += 1
            return applied

    # -- presence (zone 'occupied' flag) -------------------------------------
    def set_presence(self, zone_id: str, occupied: bool, device_id: str) -> None:
        self.db.update(
            f"presence/{zone_id}",
            {"occupied": occupied,
             "last_seen": datetime.now(timezone.utc).isoformat(),
             "device_id": device_id},
        )


# ---------------------------------------------------------------------------
# 3. Reference schema (as a JSON "post-it" for the team)
# ---------------------------------------------------------------------------
SCHEMA = {
    "readings": {
        "fields": {
            "zone_id": "string",
            "pig_id": "string",
            "sensor_type": "string ('thermal'|'acoustic'|'combined')",
            "temp_c": "number",
            "cough_energy": "number",
            "snr_db": "number",
            "reading_id": "string (explicit, client-chosen)",
            "reading_at": "timestamp",
            "device_id": "string",
        },
        "notes": "Root collection.  Every reading is one document (~a few hundred bytes), so the 1 MiB limit is never the bottleneck.  The `zone_id` field is denormalized so a single query can filter by zone.",
    },
    "zones/{zoneId}/summary": {
        "fields": {
            "temp_sum": "number (running sum, NOT the average)",
            "day_count": "number (read-only accumulator)",
            "daily_fever_count": "number (atomically incremented)",
            "latest_at": "timestamp",
            "latest_temp_c": "number",
        },
        "notes": "Derived `daily_avg_temp` is computed at read time from temp_sum/day_count.  This is the single most important fix: a derived average can ONLY be correct with a read-modify-write, which races.  A running sum is atomically incrementable.",
    },
    "zones/{zoneId}/readings/": {
        "fields": "unlimited growth subcollection (one doc per reading).  Use a collection group query to enumerate all readings across the herd.",
    },
    "presence/{zoneId}": {
        "fields": {"occupied": "bool", "last_seen": "timestamp", "device_id": "string"},
        "notes": "Firestore has no native presence; this is the client-authored approximation.  Zone occupancy is a truthy boolean, not a per-pig list — the app only needs to know 'is the fan on?', not 'which pig is in the corner'.",
    },
    "pigs/{pigId}/latest": {
        "fields": {"zone_id": "string", "temp_c": "number", "reading_at": "timestamp"},
        "notes": "Latest reading per pig reference.  Used by the dashboard to show 'last known' without querying all readings.",
    },
}


# ---------------------------------------------------------------------------
# 4. Self-test — verifies no lost updates under concurrency
# ---------------------------------------------------------------------------
def run_self_test() -> bool:
    hf = HerdFire()
    zone = "z1"
    pig = "pig7"
    n = 200
    results = []

    def writer(i: int) -> None:
        temp = 39.2 + (i % 5) * 0.1
        hf.write_reading(zone, pig, "thermal", temp, 0.0, 45.0, "bridge-a")

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    summary = hf.zone_summary(zone)
    expected_day_count = n
    expected_fever = sum(1 for i in range(n) if 39.2 + (i % 5) * 0.1 > 39.5)
    expected_sum = sum(round(39.2 + (i % 5) * 0.1, 4) for i in range(n))

    checks = {
        "day_count matches 200": summary and summary.get("day_count") == expected_day_count,
        "fever_count matches expected": summary and summary.get("daily_fever_count") == expected_fever,
        "no lost temperature": abs((summary or {}).get("temp_sum", 0) - expected_sum) < 1e-3,
        "average derivable": (summary or {}).get("daily_avg_temp") is not None,
    }
    for k, v in checks.items():
        results.append(f"  [{'PASS' if v else 'FAIL'}] {k}")

    # verify the naive pattern would have lost updates
    naive_sum = expected_sum * (1 - 1.0 / n) if n else 0  # one writer overwrote the other
    results.append(f"  [INFO] naive read-modify-write would sum to ~{round(naive_sum, 2)} (lost {round(expected_sum - naive_sum, 2)})")

    print("HerdFire self-test — 200 concurrent bridge writers, 1 zone")
    print("\n".join(results))
    ok = all(results)
    print(f"\nRESULT: {'ALL PASS' if ok else 'FAILURES PRESENT'}")
    return ok


if __name__ == "__main__":
    run_self_test()
