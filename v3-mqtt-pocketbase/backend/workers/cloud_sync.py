#!/usr/bin/env python3
"""
Cloud sync: Pi (source) -> cloud PocketBase (destination).

THE GAP THIS FILLS
------------------
`local_bridge.py` tags every record it writes with `synced: false`. Nothing
has ever read that flag. The Pi runs as a standalone access point with no
internet, so it collects thermal and mic data that the phone app — which
reads the laptop's PocketBase — never sees. That is why the capstone felt
broken while every individual service was green.

WHY IT RUNS ON THE LAPTOP, NOT THE PI
--------------------------------------
The Pi AP has no WAN (no router uplink), and Tailscale cannot help: every
node must reach the coordination server over the public internet, so a node
with no internet cannot enrol. So the Pi can only ever be the SERVER. The
laptop joins the PigPulse AP when it needs to sync and runs this.

DIRECTION OF TRAFFIC
-------------------
    laptop --(reads synced=false)--> Pi PocketBase
    laptop --(inserts)-----------> cloud PocketBase
    laptop --(marks source synced=true)-->

Idempotency: a record is only marked `synced=true` on the source AFTER the
cloud insert succeeds. Telemetry, alerts, and audio events use a deterministic
destination ID derived from the source collection and record ID, so a crash
between insertion and acknowledgement re-delivers the same record safely.
PocketBase rejects the duplicate ID; the worker verifies the destination row
exists before treating that response as successful delivery. That preserves
at-least-once delivery without creating duplicate rows. The alternative
(marking first) silently loses rows, which is the failure mode that hid the
original audio_events loss for days.

Usage:
    python3 cloud_sync.py --once          # single pass, then exit
    python3 cloud_sync.py                 # loop every SYNC_INTERVAL_S
    python3 cloud_sync.py --once --dry-run # report what WOULD be sent
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# The thermal guard lives in backend/bridge (single source of truth, shared
# with the Pi bridge). Resolve it relative to this file so the worker works
# both run directly (`python3 cloud_sync.py`) and loaded by path in tests.
_BRIDGE_DIR = Path(__file__).resolve().parents[1] / "bridge"
if str(_BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(_BRIDGE_DIR))
from thermal_guard import apply_telemetry_guard, is_thermal_alert  # noqa: E402
from concurrent.futures import ThreadPoolExecutor

# ---------------------------------------------------------------- config ---
# Source = the Pi. Reached over the PigPulse AP, so this is the AP address.
SOURCE_URL = os.environ.get("SYNC_SOURCE_URL", "http://192.168.69.1:8090")
# Destination = the cloud/laptop PocketBase.
DEST_URL = os.environ.get("SYNC_DEST_URL", "http://127.0.0.1:8090")

# Credentials come from the environment. There is deliberately no default:
# see CANON.md §5. The bridge already refuses to run without them.
SRC_EMAIL = os.environ.get("SYNC_SOURCE_EMAIL", "")
SRC_PASSWORD = os.environ.get("SYNC_SOURCE_PASSWORD", "")
DST_EMAIL = os.environ.get("SYNC_DEST_EMAIL", "")
DST_PASSWORD = os.environ.get("SYNC_DEST_PASSWORD", "")

# Only collections that actually carry a `synced` column. `devices` and `pigs`
# are reference data, not a stream, and re-sending them every cycle would be
# both wasteful and wrong (they are upserted by the bridge, not appended).
SYNCED_COLLECTIONS = ("telemetry", "alerts", "audio_events")

BATCH = int(os.environ.get("SYNC_BATCH", "200"))
# Concurrent workers for the per-row delivery (insert + mark-synced). The work
# is I/O bound, so threads overlap the round trips; see sync_once(). Measured
# on the Pi's PocketBase: a single-row round trip costs ~28 ms, so the
# sequential version capped the whole pipeline at ~33 rows/s. Set
# SYNC_WORKERS=1 to restore the old strictly-ordered behaviour.
WORKERS = max(1, int(os.environ.get("SYNC_WORKERS", "4")))
# Which end of the backlog to drain. "+timestamp" (default) is a strict
# backfill: oldest first, so history is ordered. "-timestamp" pushes the
# freshest rows first, which is what a recovery run wants — the app shows live
# data within one pass instead of waiting hours for history to catch up.
SORT = os.environ.get("SYNC_SORT", "+timestamp")
INTERVAL_S = float(os.environ.get("SYNC_INTERVAL_S", "60"))
TIMEOUT = float(os.environ.get("SYNC_TIMEOUT_S", "10"))

# ── T2: Pi clock eras ────────────────────────────────────────────────────────
# Source stamps are the Pi clock's OPINION. The Pi has no RTC and its wall
# clock has stepped four times; offsets map raw stamps onto the true timeline.
# Derived live from the Pi PocketBase on 2026-11-03 (eras 0-2 exact to the
# millisecond, era 3 to ~1 s from 3 laptop-NTP cross-checks):
#   corrected(Era0_last) == Era1_first_raw
#   corrected(Era1_last) == Era2_first_raw
#   Era 2: true time, through the 2026-11-03T07:00Z reboot.
#   Era 3: that reboot restored a fake-hwclock snapshot 2 h 25 m 15 s stale
#          (pi-laptop = -8_715 s, free-running). Ends at the anchored-bridge
#          redeploy; the raw gap to the first anchored row is verified empty.
#   Era 4: the anchored bridge stamps true time directly (offset 0).
# The ~70 s reboot seam (raw 1_793_689_236_030..1_793_689_291_164, where the
# dying boot's stream overlaps the rebooted bridge's warm-up) cannot be
# attributed from raw stamps alone; those rows are treated as Era 2.
ERA_OFFSETS_MS = (
    (1_790_819_471_315, 246_036_936),      # Era 0: clock 2.85 d behind
    (1_793_658_731_063, 2_836_325_167),    # Era 1: clock 32.83 d behind
    (1_793_689_301_461, 0),                # Era 2: true time, through the 2026-11-03 reboot
    (1_793_697_285_166, 8_715_000),        # Era 3: clock 2 h 25 m 15 s behind (fake-hwclock restore)
    (None, 0),                             # Era 4: anchored bridge, already true
)


def correct_source_timestamp(raw_ms):
    """Map a raw Pi-stamped timestamp (ms) onto the true timeline (ms)."""
    if raw_ms is None:
        return None
    try:
        raw = int(raw_ms)
    except (TypeError, ValueError):
        return raw_ms  # not a number: pass through untouched
    for upper, offset in ERA_OFFSETS_MS:
        if upper is None or raw < upper:
            return raw + offset
    return raw


def to_dest_timestamp(raw_ms):
    """Corrected true time in SECONDS — the destination's unit.

    The laptop's legacy rows are seconds; PocketBase `sort=-timestamp`
    silently breaks on mixed units, so the destination always receives
    seconds regardless of what the source stored.
    """
    corrected = correct_source_timestamp(raw_ms)
    if isinstance(corrected, int):
        return corrected // 1000
    return corrected


# Fields PocketBase generates; sending them back causes a validation error.
SERVER_FIELDS = {"id", "created", "updated", "collectionId", "collectionName",
                 "expand"}

log = logging.getLogger("cloud_sync")


# ------------------------------------------------------------------ pb ---
class PocketBase:
    """Minimal admin REST client. stdlib only — the Pi has no requests wheel
    guarantee, and this worker runs on the laptop where it definitely does."""

    def __init__(self, base: str, email: str, password: str, label: str):
        self.base = base.rstrip("/")
        self.email = email
        self.password = password
        self.label = label
        self.token: str | None = None
        self.expiry = 0.0

    def _req(self, method: str, path: str, body: dict | None = None,
             query: str = "", auth: bool = True) -> tuple[int, dict | str]:
        try:
            url = f"{self.base}{path}"
            if query:
                url = f"{url}?{query}"
            data = json.dumps(body).encode() if body is not None else None
            headers = {"Content-Type": "application/json"}
            if auth and self.token:
                headers["Authorization"] = f"Bearer {self.token}"
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            try:
                # Preserve the complete server response. In particular, PocketBase
                # validation details are JSON and can exceed an arbitrary prefix.
                error_body = e.read().decode(errors="replace")
            except Exception:
                error_body = ""
            return e.code, error_body
        except Exception as e:  # unreachable, timeout, DNS, refused, bad JSON
            return 0, f"{type(e).__name__}: {e}"

    def login(self) -> bool:
        if not (self.email and self.password):
            log.error("%s: no credentials — set SYNC_%s_EMAIL / _PASSWORD",
                      self.label, self.label.upper())
            return False
        st, body = self._req(
            "POST", "/api/admins/auth-with-password",
            {"identity": self.email, "password": self.password}, auth=False)
        if st == 200 and isinstance(body, dict) and body.get("token"):
            self.token = body["token"]
            # PocketBase admin tokens default to 15 min. Re-login well before
            # that; a 401 path also invalidates and retries once.
            self.expiry = time.time() + 600
            log.info("%s: authenticated at %s", self.label, self.base)
            return True
        log.error("%s: auth failed (HTTP %s) %s", self.label, st, body)
        return False

    def ensure(self) -> bool:
        if self.token and time.time() < self.expiry:
            return True
        return self.login()

    def unsynced(self, collection: str) -> list[dict] | None:
        st, body = self._req(
            "GET", f"/api/collections/{collection}/records",
            # Oldest first: a backlog larger than one batch must drain FIFO.
            # Newest-first would keep displacing the oldest rows forever.
            query=f"filter=(synced=false)&sort={SORT}&perPage={BATCH}")
        if st != 200 or not isinstance(body, dict):
            if st == 401:
                self.token = None
            log.error("%s: fetch %s failed (HTTP %s) %s",
                      self.label, collection, st, body)
            return None
        items = body.get("items")
        return items if isinstance(items, list) else None

    def mark_synced(self, collection: str, rec_id: str) -> bool:
        # Source PocketBase record IDs are also used in a URL path. Reject
        # malformed IDs before issuing a PATCH; never invent a source ack.
        if not isinstance(rec_id, str) or not re.fullmatch(r"[a-z0-9]{15}", rec_id):
            log.error("source: refusing invalid %s record id %r", collection, rec_id)
            return False
        st, _ = self._req("PATCH", f"/api/collections/{collection}/records/{rec_id}",
                          {"synced": True})
        if st == 401:          # token rejected early — drop it, force re-login
            self.token = None
        return st == 200

    def list_all(self, collection: str, per_page: int = 200) -> list[dict] | None:
        """Read one page of a collection (used for reference data: devices)."""
        st, body = self._req(
            "GET", f"/api/collections/{collection}/records",
            query=f"sort=deviceId&perPage={per_page}")
        if st != 200 or not isinstance(body, dict):
            if st == 401:
                self.token = None
            log.error("%s: list %s failed (HTTP %s) %s",
                      self.label, collection, st, body)
            return None
        items = body.get("items")
        return items if isinstance(items, list) else None

    def update(self, collection: str, rec_id: str, patch: dict) -> bool:
        """PATCH one record by id; malformed ids are refused before the call."""
        if not isinstance(rec_id, str) or not re.fullmatch(r"[a-z0-9]{15}", rec_id):
            log.error("%s: refusing invalid %s record id %r",
                      self.label, collection, rec_id)
            return False
        st, body = self._req(
            "PATCH", f"/api/collections/{collection}/records/{rec_id}", patch)
        if st == 401:
            self.token = None
        if st != 200:
            log.error("%s: update %s/%s failed (HTTP %s) %s",
                      self.label, collection, rec_id, st, body)
            return False
        return True

    def insert(self, collection: str, data: dict) -> bool:
        """Insert one record, preserving the original boolean API."""
        return self.insert_with_reason(collection, data)[0]

    def insert_with_reason(self, collection: str, data: dict) -> tuple[bool, str]:
        """Insert and classify the result without losing concurrent calls' state.

        The synchronization worker uses WORKERS threads sharing this client.
        A per-call return value is therefore safer than instance-level failure
        state. Only persistent destination validation/schema rejection is
        eligible for schema-drift quarantine.
        """
        record_id = data.get("id")
        if not isinstance(record_id, str) \
                or not re.fullmatch(r"[a-z0-9]{15}", record_id):
            log.error("dest: refusing invalid %s record id %r", collection, record_id)
            return False, "invalid_id"
        st, body = self._req("POST", f"/api/collections/{collection}/records", data)
        if st in (200, 201):
            return True, "ok"
        if st == 401:
            self.token = None
        if st == 400:
            try:
                error = json.loads(body)
            except (TypeError, ValueError):
                error = None
            # PocketBase 0.22.20 nests validation details under data.id:
            # {"code":400,"data":{"id":{"code":"validation_invalid_id"}}}.
            # Confirm the row exists before treating that validation as an
            # idempotent success; the same code can describe other ID errors.
            details = error.get("data") if isinstance(error, dict) else None
            id_error = details.get("id") if isinstance(details, dict) else None
            if (isinstance(id_error, dict)
                    and id_error.get("code") == "validation_invalid_id"):
                get_st, get_body = self._req(
                    "GET", f"/api/collections/{collection}/records/{record_id}")
                if get_st == 401:
                    self.token = None
                if get_st == 200 and isinstance(get_body, dict) \
                        and get_body.get("id") == record_id:
                    log.info("dest: %s/%s already exists; duplicate is idempotent",
                             collection, record_id)
                    return True, "ok"
                # A duplicate response without a confirmed existing row is an
                # uncertain acknowledgement, not evidence of schema drift.
                log.error("dest: %s/%s duplicate was not confirmed (HTTP %s) %s",
                          collection, record_id, get_st, get_body)
                return False, "uncertain"
            kind = "rejected"
        elif st in (401, 403):
            kind = "auth"
        elif st == 0:
            kind = "transport"
        elif st == 429 or st >= 500:
            kind = "server"
        else:
            kind = "rejected"
        log.error("dest: insert into %s failed (HTTP %s) %s", collection, st, body)
        return False, kind


def strip_server_fields(rec: dict) -> dict:
    return {k: v for k, v in rec.items() if k not in SERVER_FIELDS}


def destination_id(collection: str, source_id: str) -> str:
    """Return a stable PocketBase ID for one source record.

    PocketBase IDs are exactly 15 lowercase alphanumeric characters. Hashing
    the collection and source ID yields one such ID without depending on the
    source record's timestamp (which may collide at the destination's
    one-second precision).
    """
    material = f"{collection}\0{source_id}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:15]


# In-memory quarantine for records the destination persistently rejects
# (schema drift, validation failure). Bounded per process run so a permanently
# broken record cannot dominate every pass with alarm fatigue. The record is
# NEVER marked synced and never deleted — it stays visible on the source and
# a worker restart re-tries it, which requires an operator to notice the
# CRITICAL log and fix the schema instead of the data being silently lost.
# Clamp to one so a zero setting cannot divide by zero. With cap=1, a record
# is probed on every pass and is never effectively backed off.
QUARANTINE_AFTER = max(1, int(os.environ.get("SYNC_QUARANTINE_AFTER", "5")))
# Failure attempts, including skipped backoff passes so a failed boundary
# probe re-arms at the next cap multiple instead of freezing forever.
_quarantine: dict[tuple[str, str], int] = {}


def _is_safe_source_id(value) -> bool:
    """Validate a source ID before it is used in a URL or ack path."""
    if not isinstance(value, str) or not value or value != value.strip():
        return False
    if value in {".", ".."} or "/" in value or "\\" in value or "\x00" in value:
        return False
    return not any(ord(char) < 32 or ord(char) == 127 for char in value)


def _process_record(src: PocketBase, dst: PocketBase, coll: str, rec: dict,
                    dry_run: bool) -> str:
    """Deliver one source record. A bad record never aborts a whole pass."""
    try:
        return _process_record_inner(src, dst, coll, rec, dry_run)
    except Exception as e:  # per-record isolation; no ack is ever invented
        log.error("record %s/%s failed safely: %s",
                  coll, rec.get("id") if isinstance(rec, dict) else None, e,
                  exc_info=True)
        return "failed"


def _process_record_inner(src: PocketBase, dst: PocketBase, coll: str, rec: dict,
                          dry_run: bool) -> str:
    """Returns sent | failed | quarantined | suppressed | abort."""
    rec_id = rec.get("id")
    if not _is_safe_source_id(rec_id):
        log.error("source: refusing malformed %s record id %r", coll, rec_id)
        return "failed"
    # Real source PocketBase record IDs are exactly 15 lowercase alphanumerics.
    # Tests can use safe synthetic IDs on lightweight source fakes.
    if isinstance(src, PocketBase) and not re.fullmatch(r"[a-z0-9]{15}", rec_id):
        log.error("source: refusing invalid PocketBase %s record id %r", coll, rec_id)
        return "failed"
    key = (coll, rec_id)
    attempts = _quarantine.get(key, 0)
    cap = max(1, QUARANTINE_AFTER)
    # Preserve the original boundary probe at attempts=cap. Skip passes must
    # advance the attempt count, otherwise a failed boundary probe freezes
    # at cap+1 and can never reach the next cap multiple without a restart.
    if attempts >= cap and attempts % cap != 0:
        _quarantine[key] = attempts + 1
        return "quarantined"
    # Thermal alert rows are scene-camera claims with impossible
    # values (T2 decision 2026-11-02): suppress instead of deliver.
    # The source row stays intact; marking it handled keeps it out of
    # every future batch instead of retrying a row that must never
    # arrive. (Going forward the Pi bridge suppresses these at
    # ingest; this path drains the historical backlog.)
    if coll == "alerts" and is_thermal_alert(rec):
        if dry_run:
            log.info("[dry-run] would suppress thermal alert %s", rec_id)
            return "suppressed"
        if src.mark_synced(coll, rec_id):
            log.info("suppressed thermal alert %s (marked handled)", rec_id)
            return "suppressed"
        return "failed"
    payload = strip_server_fields(rec)
    if coll == "telemetry":
        payload, dropped = apply_telemetry_guard(payload)
        if dropped:
            log.info("telemetry/%s: dropped semantic fields %s",
                     rec_id, ", ".join(sorted(dropped)))
    if "timestamp" in payload:
        payload["timestamp"] = to_dest_timestamp(payload["timestamp"])
    if coll in SYNCED_COLLECTIONS:
        payload["id"] = destination_id(coll, rec_id)
    payload["synced"] = True
    if dry_run:
        log.info("[dry-run] would send %s/%s: %s",
                 coll, rec_id, json.dumps(payload)[:160])
        return "sent"
    if not dst.ensure():
        log.error("destination unreachable — aborting this pass")
        return "abort"
    insert_with_reason = getattr(dst, "insert_with_reason", None)
    if callable(insert_with_reason):
        inserted, kind = insert_with_reason(coll, payload)
    else:
        inserted = dst.insert(coll, payload)
        kind = "rejected"
    if inserted:
        # Only now mark the source. Marking first would lose rows on
        # any failure between the two calls.
        _quarantine.pop(key, None)
        if src.mark_synced(coll, rec_id):
            return "sent"
        return "failed"
    # Only persistent destination validation/schema rejection is evidence of
    # schema drift. Transport, auth, server, invalid-id, and uncertain ack are not.
    if kind == "rejected":
        _quarantine[key] = attempts + 1
        if _quarantine[key] >= cap and _quarantine[key] % cap == 0:
            log.critical(
                "QUARANTINED %s/%s after %d failed deliveries — "
                "destination persistently rejects it (schema drift?). "
                "Fix the destination schema; the source record is "
                "kept unsynced and never deleted. Payload: %s",
                coll, rec_id, cap, json.dumps(payload)[:300])
    return "failed"


DEVICE_MIRROR_FIELDS = ("status", "lastSeen", "batteryPct")
DEVICE_CREATE_FIELDS = ("name", "type", "status", "lastSeen", "batteryPct")


def mirror_devices(src: PocketBase, dst: PocketBase, dry_run: bool = False) -> dict:
    """Mirror the Pi's ``devices`` reference rows onto the destination.

    `devices` has no `synced` flag and is deliberately excluded from
    SYNCED_COLLECTIONS, so the destination kept whatever rows it was seeded
    with. Measured 2026-12-17: mirror s3-mic-01 lastSeen=0 (status online) and
    pi-thermal-01 lastSeen=2026-10-15, while the Pi bridge's reconcile_devices
    reported fresh values (s3-mic-01 1797445991 offline, pi-thermal-01 online).
    The app's Settings screen reads the mirror, so it showed "Not recently
    seen" for live hardware. Upsert by deviceId; never touch telemetry, never
    acknowledge a source row.
    """
    stats = {"devices_updated": 0, "devices_created": 0, "devices_failed": 0}
    if not src.ensure() or not dst.ensure():
        stats["devices_failed"] += 1
        return stats
    src_rows = src.list_all("devices")
    dst_rows = dst.list_all("devices")
    if src_rows is None or dst_rows is None:
        stats["devices_failed"] += 1
        return stats
    by_device = {r.get("deviceId"): r for r in dst_rows
                 if isinstance(r, dict) and r.get("deviceId")}
    for row in src_rows:
        if not isinstance(row, dict):
            continue
        device_id = row.get("deviceId")
        if not device_id:
            continue
        existing = by_device.get(device_id)
        if existing is None:
            # The destination client requires an explicit valid record id;
            # derive one deterministically so a re-run is an idempotent
            # duplicate instead of a second row.
            payload = {"id": destination_id("devices", device_id),
                       "deviceId": device_id}
            payload.update({k: row[k] for k in DEVICE_CREATE_FIELDS if k in row})
            if dry_run:
                stats["devices_created"] += 1
                continue
            if dst.insert("devices", payload):
                stats["devices_created"] += 1
            else:
                stats["devices_failed"] += 1
            continue
        want = {k: row[k] for k in DEVICE_MIRROR_FIELDS if k in row}
        patch = {k: v for k, v in want.items() if existing.get(k) != v}
        if not patch:
            continue
        if dry_run:
            stats["devices_updated"] += 1
            continue
        if dst.update("devices", existing.get("id"), patch):
            stats["devices_updated"] += 1
        else:
            stats["devices_failed"] += 1
    if stats["devices_updated"] or stats["devices_created"]:
        log.info("devices: mirrored %d updated, %d created",
                 stats["devices_updated"], stats["devices_created"])
    return stats


def sync_once(src: PocketBase, dst: PocketBase, dry_run: bool = False) -> dict:
    stats = {"sent": 0, "failed": 0, "quarantined": 0, "suppressed": 0,
             "per_collection": {}}
    for coll in SYNCED_COLLECTIONS:
        if not src.ensure():
            log.error("source unreachable — aborting this pass")
            stats["failed"] += 1
            return stats
        records = src.unsynced(coll)
        if records is None:
            stats["failed"] += 1
            continue
        # The per-record work is I/O bound: two HTTP round trips per row
        # (insert into the destination, then mark the source). The source is
        # the Pi's PocketBase on an SD card, where a single-row round trip
        # measures ~28 ms - so the sequential version was LATENCY bound, not
        # CPU bound. Threads overlap those waits; they do not parallelise the
        # row payloads themselves.
        if WORKERS > 1 and len(records) > 1:
            with ThreadPoolExecutor(max_workers=WORKERS) as pool:
                results = list(pool.map(
                    lambda r: _process_record(src, dst, coll, r, dry_run),
                    records))
        else:
            results = [_process_record(src, dst, coll, r, dry_run) for r in records]
        n = 0
        aborted = False
        for res in results:
            if res == "sent":
                n += 1
            elif res == "failed":
                stats["failed"] += 1
            elif res == "quarantined":
                stats["quarantined"] += 1
            elif res == "suppressed":
                stats["suppressed"] += 1
            elif res == "abort":
                stats["failed"] += 1
                aborted = True
        stats["per_collection"][coll] = n
        stats["sent"] += n
        if aborted:
            return stats
        if n:
            log.info("%s: synced %d record(s)", coll, n)
    return stats


def sync_pass(src: PocketBase, dst: PocketBase, dry_run: bool = False) -> dict:
    """One full pass: the synced collections plus the devices reference mirror.

    Kept separate from sync_once so the per-record delivery contract (and its
    tests) stay untouched; the worker loop calls this.
    """
    stats = sync_once(src, dst, dry_run=dry_run)
    mirrored = mirror_devices(src, dst, dry_run=dry_run)
    stats["devices"] = mirrored
    stats["failed"] += mirrored["devices_failed"]
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description="PigPulse Pi -> cloud sync")
    ap.add_argument("--once", action="store_true", help="single pass, then exit")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would be sent; change nothing")
    ap.add_argument("--interval", type=float, default=INTERVAL_S)
    ap.add_argument("--source", default=SOURCE_URL)
    ap.add_argument("--dest", default=DEST_URL)
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [sync] [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    src = PocketBase(args.source, SRC_EMAIL, SRC_PASSWORD, "source")
    dst = PocketBase(args.dest, DST_EMAIL, DST_PASSWORD, "dest")

    log.info("sync %s -> %s  (collections: %s)",
             src.base, dst.base, ", ".join(SYNCED_COLLECTIONS))
    if args.dry_run:
        log.info("DRY RUN — nothing will be written")

    if args.once:
        st = sync_pass(src, dst, dry_run=args.dry_run)
        log.info("result: %s", json.dumps(st))
        return 1 if st["failed"] else 0

    while True:
        try:
            st = sync_pass(src, dst, dry_run=args.dry_run)
            if (st["sent"] or st["failed"] or st["quarantined"]
                    or st["suppressed"]):
                log.info("pass: %s", json.dumps(st))
        except Exception as e:  # a worker that dies on one bad batch is useless
            log.error("pass failed: %s", e, exc_info=True)
        for _ in range(max(1, int(args.interval))):
            time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
