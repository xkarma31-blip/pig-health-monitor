"""Regression coverage for acknowledgement, failure accounting, and quarantine (stdlib only)."""
import importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import re
import threading
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "cloud_sync", Path(__file__).resolve().parents[1] / "cloud_sync.py")
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class Endpoint:
    def __init__(self, records=(), available=True, insert_ok=True):
        self.records = list(records)
        self.available = available
        self.insert_ok = insert_ok
        self.inserted = []
        self.acked = []

    def ensure(self):
        return self.available

    def unsynced(self, collection):
        return self.records if collection == "telemetry" else []

    def insert(self, collection, payload):
        self.inserted.append(payload)
        return self.insert_ok

    def mark_synced(self, collection, record_id):
        self.acked.append(record_id)
        return True

    def list_all(self, collection):
        return []

    def update(self, collection, record_id, patch):
        return True


class SyncTests(unittest.TestCase):
    def setUp(self):
        sync._quarantine.clear()

    def test_failed_fetch_is_not_an_empty_success(self):
        source = Endpoint()
        source.unsynced = lambda collection: None
        result = sync.sync_once(source, Endpoint())
        self.assertEqual(result["failed"], len(sync.SYNCED_COLLECTIONS))
        self.assertEqual(source.acked, [])

    def test_old_reading_is_delivered_before_acknowledgement(self):
        source = Endpoint([{"id": "old", "timestamp": 1000, "synced": False}])
        dest = Endpoint(insert_ok=False)
        result = sync.sync_once(source, dest)
        self.assertEqual(source.acked, [])
        self.assertEqual(result["failed"], 1)
        dest.insert_ok = True
        result = sync.sync_once(source, dest)
        self.assertEqual(source.acked, ["old"])
        # Delivered with its corrected stamp: the era map applies to every
        # source row (toy stamp 1000 ms -> Era 0 offset -> seconds).
        self.assertEqual(dest.inserted[-1]["timestamp"], 246_037)
        self.assertEqual(result["sent"], 1)

    def test_unreachable_source_is_failure(self):
        self.assertEqual(sync.sync_once(Endpoint(available=False), Endpoint())["failed"], 1)

    def test_unreachable_destination_is_failure(self):
        source = Endpoint([{"id": "x"}])
        self.assertEqual(sync.sync_once(source, Endpoint(available=False))["failed"], 1)
        self.assertEqual(source.acked, [])

    def test_abort_keeps_already_sent_results_in_stats(self):
        source = Endpoint([
            {"id": "first", "timestamp": 1000},
            {"id": "second", "timestamp": 2000},
        ])
        dest = Endpoint()
        checks = []

        def ensure():
            checks.append(True)
            return len(checks) == 1

        dest.ensure = ensure
        with patch.object(sync, "WORKERS", 1):
            result = sync.sync_once(source, dest)

        self.assertEqual(result["sent"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["per_collection"], {"telemetry": 1})
        self.assertEqual(source.acked, ["first"])

    def test_dry_run_never_inserts_or_acknowledges_old_data(self):
        source = Endpoint([{"id": "old", "timestamp": 1000}])
        dest = Endpoint()
        sync.sync_once(source, dest, dry_run=True)
        self.assertEqual(source.acked, [])
        self.assertEqual(dest.inserted, [])

    def test_persistently_rejected_record_is_quarantined_not_dropped(self):
        source = Endpoint([{"id": "poison", "timestamp": 2000}])
        dest = Endpoint(insert_ok=False)
        # Cap failures, then one more (the cap boundary itself is a probe pass).
        for _ in range(sync.QUARANTINE_AFTER + 1):
            result = sync.sync_once(source, dest)
            self.assertEqual(source.acked, [])
            self.assertEqual(result["failed"], 1)
        # Next pass backs off (attempt count is not a cap multiple): no
        # attempt, no new failure, record untouched on the source.
        result = sync.sync_once(source, dest)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(result["quarantined"], 1)
        self.assertEqual(source.acked, [])  # never silently marked synced
        self.assertEqual(source.records[0]["id"], "poison")  # never deleted

    def test_recovery_clears_quarantine(self):
        source = Endpoint([{"id": "flaky", "timestamp": 3000}])
        dest = Endpoint(insert_ok=False)
        for _ in range(sync.QUARANTINE_AFTER):
            sync.sync_once(source, dest)
        dest.insert_ok = True  # schema fixed / destination recovered
        result = sync.sync_once(source, dest)
        self.assertEqual(result["sent"], 1)
        self.assertEqual(source.acked, ["flaky"])

    def test_quarantine_is_per_record_not_global(self):
        source = Endpoint([
            {"id": "poison", "timestamp": 4000, "tag": "poison"},
            {"id": "healthy", "timestamp": 5000, "tag": "healthy"},
        ])
        dest = Endpoint()

        # Key on a field that survives strip_server_fields AND the T2 era
        # correction (which rewrites timestamps in flight).
        def conditional_insert(collection, payload):
            return payload.get("tag") != "poison"

        dest.insert = conditional_insert
        for _ in range(sync.QUARANTINE_AFTER + 1):
            sync.sync_once(source, dest)
        self.assertIn("healthy", source.acked)
        self.assertNotIn("poison", source.acked)

    def test_failed_boundary_probe_rearms_quarantine(self):
        source = Endpoint([{"id": "poison", "timestamp": 2000}])
        dest = Endpoint(insert_ok=False)

        # Fail QUARANTINE_AFTER - 1 times, then fail the boundary probe too.
        for _ in range(sync.QUARANTINE_AFTER + 1):
            sync.sync_once(source, dest)
        inserted_after_failed_probe = len(dest.inserted)
        self.assertNotIn("poison", source.acked)

        # Skipped passes must advance the re-arm window. No source row is
        # acknowledged while the destination still rejects it.
        for _ in range(sync.QUARANTINE_AFTER):
            sync.sync_once(source, dest)

        self.assertGreater(len(dest.inserted), inserted_after_failed_probe)
        self.assertNotIn("poison", source.acked)

    def test_one_raising_record_does_not_abort_other_records(self):
        source = Endpoint([
            {"id": "bad", "timestamp": 1000},
            {"id": "good", "timestamp": 2000},
        ])
        dest = Endpoint()
        insert_calls = []

        def insert(collection, payload):
            insert_calls.append(payload)
            if len(insert_calls) == 1:
                raise RuntimeError("malformed source record")
            return True

        dest.insert = insert
        with patch.object(sync, "WORKERS", 1):
            result = sync.sync_once(source, dest)

        self.assertEqual(result["sent"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(source.acked, ["good"])

    def test_delivery_uses_a_stable_valid_destination_id(self):
        source = Endpoint([{"id": "source-row-123", "timestamp": ERA2_FIRST_RAW}])
        dest = Endpoint()

        sync.sync_once(source, dest)

        payload = dest.inserted[0]
        self.assertEqual(payload["id"], sync.destination_id("telemetry", "source-row-123"))
        self.assertRegex(payload["id"], r"^[a-z0-9]{15}$")
        self.assertNotEqual(payload["id"], "source-row-123")

    def test_destination_id_is_scoped_to_collection(self):
        self.assertNotEqual(
            sync.destination_id("telemetry", "same-source-id"),
            sync.destination_id("alerts", "same-source-id"),
        )


class FailureClassificationTests(unittest.TestCase):
    """Transient transport/auth/server/ack ambiguity is not schema drift."""

    def setUp(self):
        sync._quarantine.clear()

    def _run(self, responses, source_id="x"):
        source = Endpoint([{"id": source_id, "timestamp": 1000}])
        dest = sync.PocketBase("http://destination", "", "", "dest")
        dest.token = "test-token"
        dest.expiry = float("inf")
        remaining = list(responses)

        def request(method, path, body=None, query="", auth=True):
            return remaining.pop(0)

        dest._req = request
        with patch.object(sync, "WORKERS", 1):
            result = sync.sync_once(source, dest)
        return result

    def test_transport_failure_does_not_advance_quarantine(self):
        result = self._run([(0, "TimeoutError: timed out")])
        self.assertEqual(result["failed"], 1)
        self.assertEqual(sync._quarantine, {})

    def test_authentication_failure_does_not_advance_quarantine(self):
        result = self._run([(401, "Unauthorized")])
        self.assertEqual(result["failed"], 1)
        self.assertEqual(sync._quarantine, {})

    def test_server_failure_does_not_advance_quarantine(self):
        result = self._run([(500, "server error")])
        self.assertEqual(result["failed"], 1)
        self.assertEqual(sync._quarantine, {})

    def test_uncertain_duplicate_acknowledgement_does_not_advance_quarantine(self):
        result = self._run([
            (400, PocketBaseInsertTests.DUPLICATE_BODY),
            (404, '{"code":404,"message":"not found"}'),
        ])
        self.assertEqual(result["failed"], 1)
        self.assertEqual(sync._quarantine, {})

    def test_destination_validation_failure_still_advances_quarantine(self):
        result = self._run([
            (400, '{"code":400,"message":"Validation failed.",'
                   '"data":{"timestamp":{"code":"validation_invalid_value"}}}'),
        ])
        self.assertEqual(result["failed"], 1)
        self.assertEqual(sync._quarantine, {("telemetry", "x"): 1})


class PocketBaseInsertTests(unittest.TestCase):
    """Only a GET-confirmed PocketBase duplicate-ID validation is success."""

    # Measured against the deployed PocketBase 0.22.20 on 2026-11-30 by
    # POSTing an already-existing telemetry ID. The validation detail is
    # nested under data.id, not at the top level.
    DUPLICATE_BODY = (
        '{"code":400,"message":"Something went wrong while processing your request.",'
        '"data":{"id":{"code":"validation_invalid_id",'
        '"message":"The model id is invalid or already exists."}}}'
    )
    RECORD_ID = "abcdefghijklmno"

    @staticmethod
    def sequence_client(*responses):
        pb = sync.PocketBase("http://destination", "", "", "dest")
        calls = []
        remaining = list(responses)

        def request(method, path, body=None, query="", auth=True):
            calls.append((method, path, body))
            return remaining.pop(0)

        pb._req = request
        pb.calls = calls
        return pb

    @staticmethod
    def client(status, body):
        pb = sync.PocketBase("http://destination", "", "", "dest")
        pb._req = lambda *args, **kwargs: (status, body)
        return pb

    def test_duplicate_id_validation_requires_get_confirmation(self):
        pb = self.sequence_client(
            (400, self.DUPLICATE_BODY),
            (200, {"id": self.RECORD_ID}),
        )
        self.assertTrue(pb.insert("telemetry", {"id": self.RECORD_ID}))
        self.assertEqual(
            [(method, path) for method, path, _ in pb.calls],
            [
                ("POST", "/api/collections/telemetry/records"),
                ("GET", f"/api/collections/telemetry/records/{self.RECORD_ID}"),
            ],
        )

    def test_duplicate_id_code_without_existing_destination_row_fails(self):
        pb = self.sequence_client(
            (400, self.DUPLICATE_BODY),
            (404, '{"code":404,"message":"The requested resource was not found."}'),
        )
        self.assertFalse(pb.insert("telemetry", {"id": self.RECORD_ID}))

    def test_non_json_400_body_is_not_idempotent_success(self):
        pb = self.client(400, "Bad Request")
        self.assertFalse(pb.insert("telemetry", {"id": self.RECORD_ID}))

    def test_other_validation_failure_is_not_idempotent_success(self):
        pb = self.client(
            400,
            '{"code":400,"message":"Validation failed.",'
            '"data":{"id":{"code":"validation_invalid_value"}}}',
        )
        self.assertFalse(pb.insert("telemetry", {"id": self.RECORD_ID}))

    def test_different_field_400_is_not_idempotent_success(self):
        pb = self.client(
            400,
            '{"code":400,"message":"Validation failed.",'
            '"data":{"timestamp":{"code":"validation_invalid_value"}}}',
        )
        self.assertFalse(pb.insert("telemetry", {"id": self.RECORD_ID}))

    def test_legacy_top_level_duplicate_envelope_is_not_success(self):
        for body in (
            '{"code":"validation_invalid_id","message":"already exists"}',
            '{"code":400,"data":{"id":"validation_invalid_id"}}',
        ):
            with self.subTest(body=body):
                pb = self.client(400, body)
                self.assertFalse(pb.insert("telemetry", {"id": self.RECORD_ID}))

    def test_unrelated_400_is_not_idempotent_success(self):
        pb = self.client(400, '{"code":400,"message":"Bad request."}')
        self.assertFalse(pb.insert("telemetry", {"id": self.RECORD_ID}))

    def test_invalid_runtime_destination_id_is_rejected_without_request(self):
        pb = self.sequence_client((201, {"id": "invalid"}))
        self.assertFalse(pb.insert("telemetry", {"id": "INVALID-ID"}))
        self.assertEqual(pb.calls, [])

    def test_real_req_parses_duplicate_error_and_confirmed_record(self):
        responses = [
            (400, self.DUPLICATE_BODY),
            (200, {"id": self.RECORD_ID, "synced": True}),
        ]
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length else b""
                calls.append((self.command, self.path,
                              json.loads(raw) if raw else None))
                status, payload = responses.pop(0)
                body = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_POST = _handle
            do_GET = _handle

            def log_message(self, _format, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            pb = sync.PocketBase(f"http://127.0.0.1:{server.server_port}",
                                 "", "", "dest")
            pb.token = "test-token"
            pb.expiry = float("inf")
            self.assertTrue(pb.insert("telemetry", {"id": self.RECORD_ID}))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual([method for method, _, _ in calls], ["POST", "GET"])
        self.assertEqual(calls[0][2]["id"], self.RECORD_ID)


class DuplicateDeliveryTests(unittest.TestCase):
    """A GET-confirmed duplicate is successful delivery and is acknowledged."""

    def setUp(self):
        sync._quarantine.clear()

    def test_duplicate_id_is_acknowledged_after_post_get_confirmation(self):
        source = Endpoint([{"id": "source-row-123", "timestamp": ERA2_FIRST_RAW}])
        dest = sync.PocketBase("http://destination", "", "", "dest")
        dest.token = "test-token"
        dest.expiry = float("inf")
        events = []

        def request(method, path, body=None, query="", auth=True):
            events.append(method)
            if method == "POST":
                self.assertEqual(body["id"], sync.destination_id(
                    "telemetry", "source-row-123"))
                self.assertNotEqual(body["id"], "source-row-123")
                self.assertTrue(body["synced"])
                return 400, PocketBaseInsertTests.DUPLICATE_BODY
            if method == "GET":
                return 200, {"id": body["id"] if body else
                             sync.destination_id("telemetry", "source-row-123")}
            return 200, {}

        original_mark = source.mark_synced

        def mark_synced(collection, record_id):
            events.append("PATCH_SOURCE")
            return original_mark(collection, record_id)

        source.mark_synced = mark_synced
        dest._req = request
        result = sync.sync_once(source, dest)

        self.assertEqual(result["sent"], 1)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(source.acked, ["source-row-123"])
        self.assertEqual(result["quarantined"], 0)
        self.assertEqual(events, ["POST", "GET", "PATCH_SOURCE"])

    def test_missing_confirmed_destination_row_is_not_acknowledged(self):
        source = Endpoint([{"id": "source-row-123", "timestamp": ERA2_FIRST_RAW}])
        dest = sync.PocketBase("http://destination", "", "", "dest")
        dest.token = "test-token"
        dest.expiry = float("inf")

        def request(method, path, body=None, query="", auth=True):
            if method == "POST":
                return 400, PocketBaseInsertTests.DUPLICATE_BODY
            return 404, {"code": 404, "message": "not found"}

        dest._req = request
        result = sync.sync_once(source, dest)

        self.assertEqual(result["sent"], 0)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(source.acked, [])

    def test_401_during_insert_is_not_acknowledged(self):
        source = Endpoint([{"id": "source-row-123", "timestamp": ERA2_FIRST_RAW}])
        dest = sync.PocketBase("http://destination", "", "", "dest")
        dest.token = "test-token"
        dest.expiry = float("inf")
        dest._req = lambda *args, **kwargs: (401, "Unauthorized")

        result = sync.sync_once(source, dest)

        self.assertEqual(result["sent"], 0)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(source.acked, [])
        self.assertIsNone(dest.token)

    def test_invalid_generated_id_cannot_be_acknowledged(self):
        source = Endpoint([{"id": "source-row-123", "timestamp": ERA2_FIRST_RAW}])
        dest = sync.PocketBase("http://destination", "", "", "dest")
        dest.token = "test-token"
        dest.expiry = float("inf")
        calls = []

        def request(method, path, body=None, query="", auth=True):
            calls.append((method, path, body))
            return 201, {"id": body["id"]}

        dest._req = request
        with patch.object(sync, "destination_id", return_value="INVALID-ID"):
            result = sync.sync_once(source, dest)

        self.assertEqual(result["sent"], 0)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(source.acked, [])
        self.assertEqual(calls, [])

    def test_audio_events_receive_corrected_stable_destination_payload(self):
        source = Endpoint()
        source.unsynced = lambda collection: (
            [{"id": "audio-row-456", "timestamp": ERA2_FIRST_RAW,
              "deviceId": "s3-mic-01", "synced": False,
              "created": "2026-01-01 00:00:00Z",
              "updated": "2026-01-01 00:00:00Z",
              "collectionId": "source_collection",
              "collectionName": "audio_events"}]
            if collection == "audio_events" else []
        )
        dest = Endpoint()

        result = sync.sync_once(source, dest)

        self.assertEqual(result["sent"], 1)
        self.assertEqual(source.acked, ["audio-row-456"])
        payload = dest.inserted[0]
        self.assertEqual(
            payload["id"], sync.destination_id("audio_events", "audio-row-456"))
        self.assertRegex(payload["id"], r"^[a-z0-9]{15}$")
        self.assertEqual(payload["timestamp"], 1_793_658_731)
        self.assertEqual(payload["deviceId"], "s3-mic-01")
        self.assertTrue(payload["synced"])
        for field in ("created", "updated", "collectionId", "collectionName"):
            self.assertNotIn(field, payload)

    def test_valid_source_id_is_not_reused_as_destination_id(self):
        source_id = "abcdefghijklmno"
        self.assertNotEqual(
            sync.destination_id("telemetry", source_id), source_id)

    def test_overlong_source_id_still_generates_a_valid_destination_id(self):
        source_id = "source-" + ("x" * 100)
        destination = sync.destination_id("telemetry", source_id)
        self.assertRegex(destination, r"^[a-z0-9]{15}$")
        self.assertNotEqual(destination, source_id)

    def test_mark_synced_rejects_malformed_id_without_a_patch_request(self):
        pb = sync.PocketBase("http://source", "", "", "source")
        calls = []
        pb._req = lambda *args, **kwargs: calls.append(args) or (200, {})
        valid_id = "abcdefghijklmno"

        self.assertTrue(pb.mark_synced("telemetry", valid_id))
        self.assertEqual(len(calls), 1)
        for malformed in (None, "", "BAD", "../record", "source-row-123", 123, "x" * 16):
            with self.subTest(malformed=malformed):
                self.assertFalse(pb.mark_synced("telemetry", malformed))
        self.assertEqual(len(calls), 1)

    def test_real_req_does_not_truncate_http_error_body(self):
        pb = sync.PocketBase("http://destination", "", "", "dest")
        body = "x" * 1000
        error = sync.urllib.error.HTTPError(
            "http://destination", 400, "Bad Request", {}, io.BytesIO(body.encode()))
        with patch.object(sync.urllib.request, "urlopen", side_effect=error):
            status, returned = pb._req("POST", "/api/collections/telemetry/records")
        self.assertEqual(status, 400)
        self.assertEqual(returned, body)

    def test_malformed_source_id_is_rejected_without_insert_or_ack(self):
        for malformed in ("", None, 123, "bad/slash"):
            with self.subTest(malformed=malformed):
                source = Endpoint([{"id": malformed, "timestamp": 1000}])
                dest = Endpoint()
                with patch.object(sync, "WORKERS", 1):
                    result = sync.sync_once(source, dest)
                self.assertEqual(result["failed"], 1)
                self.assertEqual(dest.inserted, [])
                self.assertEqual(source.acked, [])

    def test_pocketbase_source_id_must_be_pocketbase_shaped_before_insert(self):
        source = sync.PocketBase("http://source", "", "", "source")
        source.ensure = lambda: True
        source.unsynced = lambda collection: (
            [{"id": "source-row-123", "timestamp": 1000}]
            if collection == "telemetry" else [])
        source._req = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("source request must not occur for malformed id"))
        dest = Endpoint()

        with patch.object(sync, "WORKERS", 1):
            result = sync.sync_once(source, dest)

        self.assertEqual(result["failed"], 1)
        self.assertEqual(dest.inserted, [])


# ── T2: in-flight correction ─────────────────────────────────────────────────
# Grounded in the live Pi pull of 2026-11-03 (/tmp/opencode/pi_eras_live.out):
# the Pi wall clock stepped +2.85 d around 2026-10-01 and +32.83 d at the
# systemd-timesyncd first sync (2026-11-02T22:32:11Z). The offsets are exact
# to the millisecond: corrected(Era0_last) == Era1_first_raw and
# corrected(Era1_last) == Era2_first_raw. Era 3 (the 2026-11-03 reboot, clock
# 2 h 25 m 15 s behind until the anchored-bridge redeploy) is grounded in the
# same-day boundary scan: first settled row of the rebooted bridge, and a
# verified-empty raw gap to the first anchored row.

ERA0_LAST_RAW = 1_790_573_434_379   # 2026-09-28T05:30:34.379Z, as the Pi clock read it
ERA1_FIRST_RAW = 1_790_819_471_315  # 2026-10-01T01:51:11.315Z, raw
ERA1_LAST_RAW = 1_790_822_405_896   # 2026-10-01T02:40:05.896Z, raw
ERA2_FIRST_RAW = 1_793_658_731_063  # 2026-11-02T22:32:11.063Z — already true time
ERA2_LAST_RAW = 1_793_689_227_885   # 2026-11-03T07:00:27.885Z raw — last clean pre-reboot row
ERA3_FIRST_RAW = 1_793_689_301_461  # first settled row of the rebooted bridge (raw; true = raw + ERA3_OFFSET_MS)
ERA3_LAST_RAW = 1_793_697_285_165   # 2026-11-03T09:14:45.165Z raw — last stale-clock row before redeploy
ERA4_FIRST_RAW = 1_793_706_012_596  # 2026-11-03T11:40:12.596Z — first anchored (true-time) row
ERA3_OFFSET_MS = 8_715_000          # fake-hwclock restored a 2 h 25 m 15 s stale snapshot


class CorrectionTests(unittest.TestCase):
    def test_era_offsets_map_raw_pi_stamps_to_true_time(self):
        self.assertEqual(
            sync.correct_source_timestamp(ERA0_LAST_RAW), ERA1_FIRST_RAW)
        self.assertEqual(
            sync.correct_source_timestamp(ERA1_LAST_RAW), ERA2_FIRST_RAW)
        self.assertEqual(
            sync.correct_source_timestamp(ERA2_FIRST_RAW), ERA2_FIRST_RAW)

    def test_era3_reboot_stale_clock_is_corrected(self):
        # 2026-11-03: the Pi rebooted with no WAN and fake-hwclock restored a
        # snapshot 2 h 25 m 15 s stale (measured 3x against the laptop NTP
        # clock). The anchored-bridge redeploy froze the era; the raw gap to
        # the first anchored row was verified empty.
        self.assertEqual(
            sync.correct_source_timestamp(ERA2_LAST_RAW), ERA2_LAST_RAW)
        self.assertEqual(
            sync.correct_source_timestamp(ERA3_FIRST_RAW),
            ERA3_FIRST_RAW + ERA3_OFFSET_MS)
        self.assertEqual(
            sync.correct_source_timestamp(ERA3_LAST_RAW), 1_793_706_000_165)
        self.assertEqual(
            sync.correct_source_timestamp(ERA4_FIRST_RAW), ERA4_FIRST_RAW)

    def test_era3_correction_lands_between_its_neighbors(self):
        # The corrected era-3 window must sit strictly between the last true
        # era-2 row and the first anchored era-4 row — no wrap, no collision.
        stamps = [sync.correct_source_timestamp(r) for r in
                  (ERA2_LAST_RAW, ERA3_FIRST_RAW, ERA3_LAST_RAW,
                   ERA4_FIRST_RAW)]
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(len(set(stamps)), len(stamps))

    def test_destination_timestamps_are_integer_seconds(self):
        # The laptop's legacy rows are seconds; PocketBase `sort=-timestamp`
        # breaks on mixed units, so the destination always gets seconds.
        for raw in (ERA0_LAST_RAW, ERA1_LAST_RAW, ERA2_FIRST_RAW,
                    ERA3_LAST_RAW, ERA4_FIRST_RAW):
            stamp = sync.to_dest_timestamp(raw)
            self.assertIsInstance(stamp, int)
            self.assertLess(stamp, 1_000_000_000_000)  # not milliseconds
        self.assertEqual(sync.to_dest_timestamp(ERA2_FIRST_RAW), 1_793_658_731)
        self.assertEqual(sync.to_dest_timestamp(ERA3_LAST_RAW), 1_793_706_000)

    def test_missing_or_nonnumeric_timestamp_passes_through(self):
        self.assertIsNone(sync.correct_source_timestamp(None))
        self.assertEqual(sync.correct_source_timestamp("oops"), "oops")


class SyncGuardTests(unittest.TestCase):
    """The thermal guard applies in flight: the cloud never receives the
    pig-temperature claim, and thermal alert rows are never delivered."""

    def test_thermal_claims_stripped_and_timestamp_in_seconds(self):
        source = Endpoint([{
            "id": "t1", "timestamp": ERA2_FIRST_RAW, "synced": False,
            "bodyTemp": 476.89, "temperature": 400.1,
            "status": "OUT_OF_BAND", "verdict": "OUT_OF_BAND", "alerts": 1,
            "center": 476.89, "hotspot": 480.2, "min": 31.0, "ambient": 49.3,
        }])
        dest = Endpoint()
        result = sync.sync_once(source, dest)
        payload = dest.inserted[0]
        for field in ("bodyTemp", "temperature", "status", "verdict", "alerts"):
            self.assertNotIn(field, payload)
        self.assertEqual(payload["center"], 476.89)            # raw value survives
        self.assertEqual(payload["timestamp"], 1_793_658_731)  # seconds
        self.assertTrue(payload["synced"])
        self.assertEqual(result["sent"], 1)

    def test_mic_ambient_is_rehomed_not_lost(self):
        source = Endpoint([{
            "id": "m1", "timestamp": ERA2_FIRST_RAW, "synced": False,
            "mic": True, "rms": 23991, "peak": 62092, "sr": 48000,
            "humidity": 55.5, "temperature": 31.11,
            "bodyTemp": 0, "status": "", "verdict": "", "alerts": 0,
        }])
        dest = Endpoint()
        sync.sync_once(source, dest)
        payload = dest.inserted[0]
        self.assertNotIn("temperature", payload)
        self.assertEqual(payload["ambient"], 31.11)
        self.assertEqual(payload["humidity"], 55.5)

    def test_device_status_survives_the_guard(self):
        source = Endpoint([{"id": "d1", "timestamp": ERA2_FIRST_RAW,
                            "deviceId": "s3-mic-01", "status": "online"}])
        dest = Endpoint()
        sync.sync_once(source, dest)
        self.assertEqual(dest.inserted[0]["status"], "online")

    def test_thermal_alert_rows_are_suppressed_not_delivered(self):
        source = Endpoint()
        source.unsynced = lambda collection: (
            [{"id": "bad", "timestamp": ERA2_FIRST_RAW, "synced": False,
              "type": "HYPERTHERMIA", "severity": "critical"}]
            if collection == "alerts" else [])
        dest = Endpoint()
        result = sync.sync_once(source, dest)
        self.assertEqual(dest.inserted, [])      # never forwarded
        self.assertEqual(source.acked, ["bad"])  # marked handled, not retried
        self.assertEqual(result["suppressed"], 1)

    def test_unrelated_alerts_still_flow(self):
        source = Endpoint()
        source.unsynced = lambda collection: (
            [{"id": "mic1", "timestamp": ERA2_FIRST_RAW, "synced": False,
              "type": "MIC_DISCONNECTED", "severity": "warning"}]
            if collection == "alerts" else [])
        dest = Endpoint()
        result = sync.sync_once(source, dest)
        self.assertEqual(len(dest.inserted), 1)
        self.assertRegex(dest.inserted[0]["id"], r"^[a-z0-9]{15}$")
        self.assertEqual(result["suppressed"], 0)
        self.assertEqual(source.acked, ["mic1"])


class ReferenceEndpoint(Endpoint):
    """Fake for the devices reference collection (no synced flag)."""

    def __init__(self, rows=()):
        super().__init__()
        self.rows = [dict(r) for r in rows]
        self.updated = []
        self.created = []

    def list_all(self, collection):
        return [dict(r) for r in self.rows] if collection == "devices" else []

    def update(self, collection, record_id, patch):
        self.updated.append((collection, record_id, dict(patch)))
        for row in self.rows:
            if row.get("id") == record_id:
                row.update(patch)
        return True

    def insert(self, collection, payload):
        self.created.append((collection, dict(payload)))
        return True


class DeviceMirrorTests(unittest.TestCase):
    def setUp(self):
        sync._quarantine.clear()

    def test_stale_destination_rows_are_patched_and_missing_rows_created(self):
        # Measured 2026-12-17: Pi devices were fresh (bridge reconcile_devices)
        # while the laptop mirror still held lastSeen=0 (s3-mic-01) and
        # 2026-10-15 (pi-thermal-01) because cloud_sync skips `devices`.
        source = ReferenceEndpoint([
            {"id": "bnom3xcodif2jw8", "deviceId": "pi-thermal-01", "status": "online",
             "lastSeen": 1797482787, "batteryPct": 0, "name": "PigPulse Pi", "type": "thermal"},
            {"id": "e5zdrp8l5dg4tib", "deviceId": "s3-mic-01", "status": "offline",
             "lastSeen": 1797445991, "batteryPct": 0, "name": "ESP32-S3", "type": ""},
            {"id": "v2atpmhd3fjsnti", "deviceId": "esp32-001", "status": "offline",
             "lastSeen": 1788318056, "batteryPct": 78, "name": "Node", "type": "esp32"},
        ])
        dest = ReferenceEndpoint([
            {"id": "zss8317l3m98dkf", "deviceId": "pi-thermal-01", "status": "offline",
             "lastSeen": 1792023963620, "batteryPct": 0},
            {"id": "e5zdrp8l5dg4tib", "deviceId": "s3-mic-01", "status": "online",
             "lastSeen": 0, "batteryPct": 0},
        ])
        stats = sync.mirror_devices(source, dest)
        self.assertEqual(stats["devices_updated"], 2)
        self.assertEqual(stats["devices_created"], 1)
        self.assertEqual(stats["devices_failed"], 0)
        by_device = {r["deviceId"]: r for r in dest.rows}
        self.assertEqual(by_device["pi-thermal-01"]["status"], "online")
        self.assertEqual(by_device["pi-thermal-01"]["lastSeen"], 1797482787)
        self.assertEqual(by_device["s3-mic-01"]["status"], "offline")
        self.assertEqual(by_device["s3-mic-01"]["lastSeen"], 1797445991)
        created = dest.created[0][1]
        self.assertEqual(created["deviceId"], "esp32-001")
        self.assertEqual(created["batteryPct"], 78)
        self.assertRegex(created["id"], r"^[a-z0-9]{15}$")
        self.assertEqual(created["id"], sync.destination_id("devices", "esp32-001"))
        # The mirror must never rewrite telemetry or acknowledge source rows.
        self.assertEqual(source.acked, [])
        self.assertTrue(all(c == "devices" for c, _ in dest.created))

    def test_second_pass_is_a_no_op(self):
        source = ReferenceEndpoint([
            {"id": "e5zdrp8l5dg4tib", "deviceId": "s3-mic-01", "status": "offline",
             "lastSeen": 1797445991, "batteryPct": 0, "name": "ESP32-S3", "type": ""},
        ])
        dest = ReferenceEndpoint([
            {"id": "e5zdrp8l5dg4tib", "deviceId": "s3-mic-01", "status": "offline",
             "lastSeen": 1797445991, "batteryPct": 0},
        ])
        stats = sync.mirror_devices(source, dest)
        self.assertEqual(stats["devices_updated"], 0)
        self.assertEqual(stats["devices_created"], 0)
        self.assertEqual(dest.updated, [])

    def test_dry_run_changes_nothing(self):
        source = ReferenceEndpoint([
            {"id": "e5zdrp8l5dg4tib", "deviceId": "s3-mic-01", "status": "offline",
             "lastSeen": 1797445991, "batteryPct": 0},
            {"id": "v2atpmhd3fjsnti", "deviceId": "esp32-001", "status": "offline",
             "lastSeen": 1788318056, "batteryPct": 78},
        ])
        dest = ReferenceEndpoint([
            {"id": "e5zdrp8l5dg4tib", "deviceId": "s3-mic-01", "status": "online",
             "lastSeen": 0, "batteryPct": 0},
        ])
        stats = sync.mirror_devices(source, dest, dry_run=True)
        self.assertEqual(stats["devices_updated"], 1)
        self.assertEqual(stats["devices_created"], 1)
        self.assertEqual(dest.updated, [])
        self.assertEqual(dest.created, [])

    def test_sync_pass_runs_the_device_mirror(self):
        source = ReferenceEndpoint([
            {"id": "e5zdrp8l5dg4tib", "deviceId": "s3-mic-01", "status": "offline",
             "lastSeen": 1797445991, "batteryPct": 0},
        ])
        dest = ReferenceEndpoint([
            {"id": "e5zdrp8l5dg4tib", "deviceId": "s3-mic-01", "status": "online",
             "lastSeen": 0, "batteryPct": 0},
        ])
        result = sync.sync_pass(source, dest)
        self.assertEqual(result["devices"]["devices_updated"], 1)
        self.assertEqual(dest.rows[0]["lastSeen"], 1797445991)
        self.assertEqual(result["failed"], 0)

    def test_failed_device_mirror_counts_as_failure(self):
        source = ReferenceEndpoint([{"deviceId": "x-01", "status": "online", "lastSeen": 1}])
        dest = ReferenceEndpoint()
        dest.list_all = lambda collection: None
        stats = sync.mirror_devices(source, dest)
        self.assertEqual(stats["devices_failed"], 1)


if __name__ == "__main__":
    unittest.main()
