#!/usr/bin/env python3
"""State-machine tests for ambient_ingest.py — no broker, no hardware.

Feeds synthetic MQTT messages straight into AmbientIngest._on_message (the
same entry point paho calls) and checks the computed state. Time is rewound by
adjusting the monotonic bookkeeping instead of sleeping, so the whole file
runs in milliseconds.

    cd backend/thermal-pi && python3 -m unittest tests.test_ambient_ingest -v
    # or
    python3 backend/thermal-pi/tests/test_ambient_ingest.py
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import ambient_ingest as ai  # noqa: E402

TOPIC = "pig/s3-mic-01/telemetry"


class FakeMsg:
    def __init__(self, payload: str, topic: str = TOPIC, retain: bool = False):
        self.topic = topic
        self.payload = payload.encode()
        self.retain = retain


class AmbientStateTests(unittest.TestCase):

    def setUp(self):
        self.ing = ai.AmbientIngest()

    def feed(self, payload: str, topic: str = TOPIC):
        self.ing._on_message(None, None, FakeMsg(payload, topic))

    def rewind(self, seconds: float):
        """Age every stored timestamp by `seconds` (instead of sleeping)."""
        for attr in ("_last_msg", "_last_ambient"):
            v = getattr(self.ing, attr)
            if v is not None:
                setattr(self.ing, attr, v - seconds)

    def rewind_ambient_only(self, seconds: float):
        """Age only the ambient clock (the ESP keeps publishing telemetry)."""
        if self.ing._last_ambient is not None:
            self.ing._last_ambient -= seconds

    # ---- baseline states ------------------------------------------------

    def test_broker_down_is_mqtt_offline(self):
        self.assertEqual(self.ing.snapshot()["state"], "mqtt-offline")

    def test_connected_but_silent_is_no_data(self):
        self.ing._connected = True
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "no-data")
        self.assertIsNone(s["temperature"])

    def test_esp_online_without_ambient_keys_is_sht_missing(self):
        self.ing._connected = True
        self.feed('{"mic":true,"rms":10,"peak":20,"sr":48000}')
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "sht-missing")
        self.assertIsNone(s["temperature"])
        self.assertIsNone(s["humidity"])
        self.assertTrue(s["micOnline"])

    # ---- happy path -----------------------------------------------------

    def test_fresh_ambient_is_live(self):
        self.ing._connected = True
        self.feed('{"mic":true,"rms":10,"peak":20,"sr":48000,'
                  '"temperature":34.09,"humidity":65.07}')
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "live")
        self.assertTrue(s["ok"])
        self.assertAlmostEqual(s["temperature"], 34.09)
        self.assertAlmostEqual(s["humidity"], 65.07)
        self.assertEqual(s["device"], "s3-mic-01")
        self.assertEqual(s["ambientCount"], 1)

    def test_humidity_only_still_counts(self):
        self.ing._connected = True
        self.feed('{"mic":true,"humidity":65.0}')
        self.assertEqual(self.ing.snapshot()["state"], "live")

    def test_keyless_message_between_reads_keeps_live(self):
        """Regression (found live on the Pi 2026-11-03): the ESP attaches the
        ambient keys to only SOME of its ~1 s messages — a keyless message
        right after a fresh read must not read as a missing sensor."""
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":33.4,"humidity":72.5}')
        for _ in range(3):
            self.feed('{"mic":true,"rms":10,"peak":20,"sr":48000}')
        self.assertEqual(self.ing.snapshot()["state"], "live")

    # ---- ageing ---------------------------------------------------------

    def test_old_ambient_is_stale(self):
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":34.09,"humidity":65.07}')
        self.rewind(ai.LIVE_S + 15.0)          # fresh enough for the ESP...
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "stale")  # ...but the SHT read is old
        self.assertTrue(s["ok"])               # values exist; state marks staleness
        self.assertGreater(s["ambientAgeS"], ai.LIVE_S)

    def test_ambient_silent_beyond_offline_window_is_sht_missing(self):
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":33.4,"humidity":72.5}')
        self.rewind_ambient_only(ai.OFFLINE_S + 30.0)   # ESP still publishing
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "sht-missing")
        self.assertAlmostEqual(s["temperature"], 33.4)  # old value is kept

    def test_silent_beyond_offline_window_is_esp_offline(self):
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":34.09,"humidity":65.07}')
        self.rewind(ai.OFFLINE_S + 60.0)
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "esp-offline")
        # Values are kept for display — the state, not erasure, marks them old.
        self.assertAlmostEqual(s["temperature"], 34.09)
        # micOnline describes the live claim, not the last message ever seen.
        # Measured 2026-12-17: /ambient said micOnline=true with ageS=36252.9
        # while /esp/status said connected=false — the last message (10 h old)
        # carried mic:true. A mic that has not reported for OFFLINE_S is not
        # online, exactly like a stale socket.
        self.assertFalse(s["micOnline"])

    # ---- retained replay (MQTT RETAIN=1 on reconnect/restart) -----------

    def test_retained_replay_never_looks_live(self):
        """A retained message on subscribe is last-known, not fresh.

        Measured 2026-12-17 on the Pi: every thermal-pi restart re-delivered
        the 10 h old retained S3 payload (mic:true, rms>0) and /ambient showed
        state=live with micOnline=true until OFFLINE_S elapsed.
        """
        self.ing._connected = True
        self.ing._on_message(None, None, FakeMsg(
            '{"mic":true,"rms":114020,"temperature":29.72,"humidity":77.59}',
            retain=True,
        ))
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "no-data")
        self.assertFalse(s["micOnline"])
        self.assertIsNone(s["ageS"])
        self.assertEqual(s["msgCount"], 0)
        # Values are still shown (last known), but not advertised as fresh.
        self.assertAlmostEqual(s["temperature"], 29.72)
        self.assertAlmostEqual(s["humidity"], 77.59)
        self.assertIsNone(s["lastAmbientWall"])

    def test_retained_lwt_replay_is_esp_offline(self):
        self.ing._connected = True
        self.ing._on_message(None, None, FakeMsg(
            '{"mic":false,"rms":0,"peak":0,"sr":48000}', retain=True,
        ))
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "esp-offline")
        self.assertFalse(s["micOnline"])

    def test_retained_replay_does_not_refresh_a_dead_stream(self):
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":34.09,"humidity":65.07}')
        self.rewind(ai.OFFLINE_S + 60.0)
        self.ing._on_message(None, None, FakeMsg(
            '{"mic":true,"rms":10,"temperature":34.09,"humidity":65.07}',
            retain=True,
        ))
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "esp-offline")
        self.assertFalse(s["micOnline"])

    def test_live_message_after_retained_replay_goes_live(self):
        self.ing._connected = True
        self.ing._on_message(None, None, FakeMsg(
            '{"mic":true,"temperature":29.72,"humidity":77.59}', retain=True,
        ))
        self.feed('{"mic":true,"temperature":29.72,"humidity":77.59}')
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "live")
        self.assertTrue(s["micOnline"])
        self.assertEqual(s["msgCount"], 1)

    def test_lwt_marks_mic_offline(self):
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":34.09,"humidity":65.07}')
        self.feed('{"mic":false,"rms":0,"peak":0,"sr":48000}')
        self.assertFalse(self.ing.snapshot()["micOnline"])

    # ---- LWT / recovery -------------------------------------------------

    def test_retained_lwt_makes_esp_offline_and_keeps_last_values(self):
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":34.09,"humidity":65.07}')
        self.feed('{"mic":false,"rms":0,"peak":0,"sr":48000}')  # retained will
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "esp-offline")
        self.assertAlmostEqual(s["temperature"], 34.09)
        self.assertAlmostEqual(s["humidity"], 65.07)

    def test_esp_recovery_returns_to_live(self):
        self.ing._connected = True
        self.feed('{"mic":false,"rms":0,"peak":0,"sr":48000}')
        self.feed('{"mic":true,"temperature":34.10,"humidity":65.00}')
        self.assertEqual(self.ing.snapshot()["state"], "live")

    # ---- source discipline: only ESP telemetry feeds the card ------------

    PI_THERMAL = ('{"deviceId":"pi-thermal-01","bodyTemp":35.8,'
                  '"temperature":31.9,"center":35.8,"hotspot":37.1,'
                  '"max":42.6,"min":30.8,"ambient":38.0}')
    PI_THERMAL_TOPIC = "pig/pi-thermal-01/telemetry"

    def test_pi_thermal_telemetry_is_ignored(self):
        """Regression (live 2026-11-03): pi-thermal-01's thermal telemetry
        carries a `temperature` key too — the MLX90640's ambient estimate,
        not the SHT45. It must never feed the SHT45 card."""
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":33.4,"humidity":72.5}')
        self.feed(self.PI_THERMAL, topic=self.PI_THERMAL_TOPIC)
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "live")            # ESP read still fresh
        self.assertAlmostEqual(s["temperature"], 33.4)  # NOT the MLX estimate
        self.assertEqual(s["device"], "s3-mic-01")
        self.assertEqual(s["msgCount"], 1)              # pi-thermal ignored

    def test_pi_thermal_telemetry_cannot_mask_an_offline_esp(self):
        """The live failure this gate exists for: with the ESP down, the Pi's
        ~1 Hz thermal telemetry kept the stream alive and the card displayed
        the MLX estimate (31.9 C) labelled as the SHT45."""
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":34.09,"humidity":65.07}')
        self.feed('{"mic":false,"rms":0,"peak":0,"sr":48000}')  # retained will
        for _ in range(3):
            self.feed('{"deviceId":"pi-thermal-01","temperature":31.9}',
                      topic=self.PI_THERMAL_TOPIC)
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "esp-offline")
        self.assertAlmostEqual(s["temperature"], 34.09)
        self.assertAlmostEqual(s["humidity"], 65.07)
        self.assertEqual(s["device"], "s3-mic-01")
        self.assertEqual(s["msgCount"], 2)              # ESP + LWT only

    # ---- robustness -----------------------------------------------------

    def test_garbage_payload_is_ignored(self):
        self.ing._connected = True
        self.feed("not json at all")
        self.feed("[1,2,3]")                    # valid JSON, wrong shape
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "no-data")
        self.assertEqual(s["msgCount"], 0)

    def test_topic_without_device_is_tolerated(self):
        self.ing._connected = True
        self.feed('{"mic":true,"temperature":1.0}', topic="pig/telemetry")
        s = self.ing.snapshot()
        self.assertIsNone(s["device"])
        self.assertEqual(s["state"], "live")

    # ---- the trailing-comma defect (measured 2026-11-12 on the Pi) --------

    # Captured verbatim from the live board via
    #   mosquitto_sub -h 127.0.0.1 -p 1883 -t pig/s3-mic-01/telemetry
    # The trailing comma before `}` makes the document invalid JSON, so a
    # strict parser rejects it and the SHT45 reading it carries is lost.
    TRAILING_COMMA_PAYLOAD = (
        '{"mic":true,"rms":162368,"peak":387570,"sr":48000,'
        '"temperature":34.25,"humidity":65.50,"irf":0,"irr":0,'
        '"txd":23489280,"txp":39,"txr":54,"rssi":-33,"heap":214384,'
        '"sps":48031,"batch":512,"bps":96063,"opk":2968,"clip":0,'
        '"dc":-33,"omin":-1580,"omax":2968,"smin":-2546,"smax":3297,'
        '"boots":1,"rr":1,"br":0,"txp":34,}'
    )

    def test_trailing_comma_payload_is_accepted(self):
        """The real broken payload must still yield its SHT45 reading."""
        import json as _json
        # Precondition: the strict parser really does reject it.
        with self.assertRaises(ValueError):
            _json.loads(self.TRAILING_COMMA_PAYLOAD)

        self.ing._connected = True
        self.feed(self.TRAILING_COMMA_PAYLOAD)
        s = self.ing.snapshot()
        self.assertEqual(s["state"], "live")
        self.assertAlmostEqual(s["temperature"], 34.25, places=2)
        self.assertAlmostEqual(s["humidity"], 65.50, places=2)
        self.assertEqual(s["ambientCount"], 1)
        self.assertEqual(s["msgCount"], 1)

    def test_trailing_comma_without_ambient_keys_is_still_mic_online(self):
        """The keyless variant (no SHT45 reading) must not look like a fault."""
        self.ing._connected = True
        self.feed(
            '{"mic":true,"rms":154448,"peak":461978,"sr":48000,'
            '"irf":0,"irr":0,"txd":23489280,"txp":39,"txr":54,'
            '"rssi":-33,"heap":214384,"sps":48031,"batch":512,'
            '"bps":96063,"opk":1628,"clip":0,"dc":-30,'
            '"omin":-1253,"omax":464,"smin":-800,"smax":250,'
            '"boots":1,"rr":1,"br":0,"txp":34,}'
        )
        s = self.ing.snapshot()
        self.assertTrue(s["micOnline"])
        self.assertEqual(s["state"], "sht-missing")
        self.assertEqual(s["ambientCount"], 0)


class TolerantJsonTests(unittest.TestCase):
    """The transport-side helper that rescues the trailing-comma payload."""

    def setUp(self):
        sys.path.insert(0, os.path.join(
            os.path.dirname(HERE), os.pardir, "bridge"))
        from json_lenient import loads_lenient, strip_trailing_commas
        self.loads = loads_lenient
        self.strip = strip_trailing_commas

    def tearDown(self):
        sys.path.pop(0)

    def test_valid_json_is_unchanged(self):
        self.assertEqual(self.loads('{"a":1,"b":[1,2]}'), {"a": 1, "b": [1, 2]})

    def test_trailing_comma_object_is_repaired(self):
        self.assertEqual(self.loads('{"a":1,"b":2,}'), {"a": 1, "b": 2})

    def test_trailing_comma_array_is_repaired(self):
        self.assertEqual(self.loads('[1,2,]'), [1, 2])

    def test_trailing_comma_before_whitespace_closing_brace(self):
        self.assertEqual(self.loads('{"a":1,  }'), {"a": 1})

    def test_genuinely_broken_payload_still_raises(self):
        with self.assertRaises(ValueError):
            self.loads('{"a":1,,"b":2}')

    def test_not_json_still_raises(self):
        with self.assertRaises(ValueError):
            self.loads('not json at all')

    def test_comma_inside_a_string_is_not_stripped(self):
        self.assertEqual(self.loads('{"a":"x,}"}'), {"a": "x,}"})

    def test_comma_in_string_survives_when_document_is_also_broken(self):
        """The repair path must not corrupt a string value.

        A naive regex that strips `,}` would turn the value "x,}" into "x}".
        The document here is genuinely invalid (trailing comma) so the repair
        path really runs -- this is the case that proves string awareness.
        """
        self.assertEqual(
            self.loads('{"a":"x,}","b":1,}'),
            {"a": "x,}", "b": 1},
        )

    def test_bracket_text_inside_string_survives(self):
        self.assertEqual(
            self.loads('{"a":"[1,2,]","b":[3,],}'),
            {"a": "[1,2,]", "b": [3]},
        )

    def test_escaped_quote_does_not_end_the_string_early(self):
        self.assertEqual(
            self.loads(r'{"a":"say \"hi,\" now","b":1,}'),
            {"a": 'say "hi," now', "b": 1},
        )

    def test_bytes_input_is_accepted(self):
        self.assertEqual(self.loads(b'{"a":1,}'), {"a": 1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
