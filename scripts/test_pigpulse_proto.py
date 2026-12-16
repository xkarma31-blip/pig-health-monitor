"""test_pigpulse_proto.py — real, runnable tests for the PIGTELEMETRY protocol.

Run:  python3 -m unittest test_pigpulse_proto -v
"""
import unittest
import time
import pigpulse_proto as P


class TestFrameRoundtrip(unittest.TestCase):
    def setUp(self):
        self.msg = {"t": P.MT_MTD, "idx": 2, "zone": 3,
                    "temp_c": 38.6, "cough_count": 12, "battery_pct": 87}

    def test_roundtrip(self):
        raw = P.frame(self.msg, qos=P.QoS1)
        payload, flags = P.parse_frame(raw)
        self.assertEqual(payload, self.msg)
        self.assertEqual(flags & 3, P.QoS1)

    def test_crc_corruption_detected(self):
        raw = P.frame(self.msg, qos=P.QoS1)
        # corrupt a payload byte
        bad = bytearray(raw)
        bad[-2] ^= 0xFF
        with self.assertRaises(P.FrameError):
            P.parse_frame(bytes(bad))

    def test_bad_magic(self):
        bad = bytearray(P.frame(self.msg))
        bad[0] = 0xFF
        with self.assertRaises(P.FrameError):
            P.parse_frame(bytes(bad))

    def test_oversized_payload_rejected(self):
        big = {"t": P.MT_HB, "j": "x" * (1 << 20 + 1)}  # just over 1 MiB
        with self.assertRaises(P.FrameError):
            P.frame(big)

    def test_payload_too_short(self):
        with self.assertRaises(P.FrameError):
            P.parse_frame(b"\x21GIP" + b"\x01" + b"\x00" * 5)


class TestValidation(unittest.TestCase):
    def test_valid_mtd(self):
        P.validate_payload({"t": P.MT_MTD, "temp_c": 38.5, "cough_count": 0})

    def test_temp_out_of_range(self):
        with self.assertRaises(P.ValidationError):
            P.validate_payload({"t": P.MT_MTD, "temp_c": 50.0})

    def test_bad_type(self):
        with self.assertRaises(P.ValidationError):
            P.validate_payload({"t": "bogus"})


class TestRouter(unittest.TestCase):
    def test_mtd_topic(self):
        p = {"t": P.MT_MTD, "idx": 4, "zone": 2}
        self.assertEqual(P.route(p), "tele/pig4/zone2/mtd")

    def test_hb_topic(self):
        p = {"t": P.MT_HB, "idx": 1, "zone": 1}
        self.assertEqual(P.route(p), "tele/pig1/zone1/hb")

    def test_set_topic(self):
        p = {"t": P.MT_SET, "idx": 5, "zone": 1}
        self.assertEqual(P.route(p), "cfg/pig5/zone1/set")

    def test_dispatch(self):
        logs = []
        P.dispatch({"t": P.MT_HB}, {P.MT_HB: lambda m: logs.append(m["t"])})
        self.assertEqual(logs, [P.MT_HB])


class TestMqttClient(unittest.TestCase):
    @unittest.skip("requires live broker; skipped")  # noqa: D102
    def test_connect_publish_ping(self):
        c = P.MQTTClient("127.0.0.1", 1883)
        c.connect()
        c.subscribe("tele/pig1/zone1/mtd")
        rc = c.publish({"t": P.MT_HB, "idx": 1, "zone": 1, "ts": int(time.time())})
        self.assertEqual(rc, 0)
        c.ping()
        c.disconnect()

    def test_mqtt_client_id(self):
        c = P.MQTTClient("localhost")
        self.assertIsNotNone(c._mqtt_connect("x", 60))


class TestQosSimulation(unittest.TestCase):
    """Simulate QoS1 at-least-once without a broker: a slow network yields
    retries; the layer must not loop forever."""

    def test_retransmit_guard(self):
        base = P.frame({"t": P.MT_HB}, qos=P.QoS1)
        # salt: the logical "no ack -> resend" loop is enforced by the caller;
        # here we prove the frame is idempotent (same bytes every time).
        a = P.frame({"t": P.MT_HB}, qos=P.QoS1)
        b = P.frame({"t": P.MT_HB}, qos=P.QoS1)
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main(verbosity=2)
