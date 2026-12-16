"""pigpulse_proto.py — PIGTELEMETRY wire protocol + Mojo-based MQTT client
for PigPulse multi-pig zone health monitoring (ESP32-S3  -> RPi  -> Firebase).

Wire frame (network byte order, little-endian for CRC):
  [ magic 4B ] [ ver 1B ] [ flags 1B ] [ payload_len 4B ]
  <payload JSON compact> [ CRC32 4B ]

  magic  = 0x50494721  ("PIG!")
  ver    = 1
  flags  = { bits0-1: QoS(0/1/2), bit2: dir 1=sensor->gw, 0=gw->sensor }
  payload_len = uint32 big-endian
  payload  = compact JSON (ASCII)
  CRC32    = unsigned LE, over magic+ver+flags+payload_len+payload

Message types (payload "t" field):
  "hb"   heartbeat / liveness
  "mtd"  multi-pig telemetry (temp, cough, zone, battery)
  "set"  gateway->sensor configuration command
  "ack"  QoS2 acknowledgment
  "naq"  negative ack (crc failure / frame error)

Quality of service (flags in first frame of a stream):
  QoS0: fire-and-forget; no retry
  QoS1: at-least-once; sensor retransmits on no ACK within timeout
  QoS2: exactly-once; SYN / SYN-ACK / ACK handshake (reply_token)

Router: topic hierarchy  tele/pig{idx}/zone{z}/{type}  (matches farm MQTT
convention /env/[sensor_type]/[node_id] from the MDPI 2025 study).
"""

from __future__ import annotations

import json
import socket
import ssl
import struct
import time
import zlib

MAGIC = b"PIG!"
VERSION = 1
CHECKSUM_LEN = 4
HEADER_LEN = 4 + 1 + 1 + 4  # magic + ver + flags + len

# QoS levels
QoS0, QoS1, QoS2 = 0, 1, 2

# Message type constants
MT_HB = "hb"
MT_MTD = "mtd"
MT_SET = "set"
MT_ACK = "ack"
MT_NAQ = "naq"

# Sensor value bounds (SiC / pig physiology sanity)
VALID = {
    "temp_c": (34.0, 42.0),      # pig core ~38.5C; alarm below 34 / above 42
    "cough_count": (0, 5000),
    "battery_pct": (0, 100),
    "uptime_s": (0, 31536000),   # 1 year
}


class ProtocolError(Exception):
    """Base error for protocol failures."""


class FrameError(ProtocolError):
    """Bad frame (magic, length, CRC)."""


class ValidationError(ProtocolError):
    """Payload value out of physiological bounds."""


def crc32(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def encode(payload: dict) -> bytes:
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    MAX_PAYLOAD = 1 << 20  # 1 MiB — realistic cap for sensor JSON frames
    if len(raw) > MAX_PAYLOAD:
        raise FrameError("payload too large: %d bytes > %d" % (len(raw), MAX_PAYLOAD))
    return raw


def decode(data: bytes) -> dict:
    """Parse a bare payload dict (no framing)."""
    return json.loads(data.decode("ascii"))


def parse_frame(raw: bytes) -> tuple[dict, int]:
    """Parse a fully framed message. Returns (payload_dict, flags).
    Raises FrameError on any structural mismatch."""
    if len(raw) < HEADER_LEN + CHECKSUM_LEN:
        raise FrameError("frame too short: %d bytes" % len(raw))
    magic, ver, flags,plen = struct.unpack_from("<4sBBI", raw, 0)
    if magic != MAGIC:
        raise FrameError("bad magic %s" % magic)
    if ver != VERSION:
        raise FrameError("unsupported version %d" % ver)
    if plen > len(raw) - HEADER_LEN:
        raise FrameError("payload_len overlength: %d vs %d" % (plen, len(raw) - HEADER_LEN))
    payload = raw[HEADER_LEN:HEADER_LEN + plen]
    expect_crc = raw[HEADER_LEN + plen:HEADER_LEN + plen + CHECKSUM_LEN]
    actual = crc32(raw[0:HEADER_LEN + plen])
    have = struct.unpack("<I", expect_crc)[0]
    if actual != have:
        raise FrameError("crc mismatch: computed %08x got %08x" % (actual, have))
    return decode(payload), flags


def frame(payload: dict, qos: int = QoS1, direction: int = 1) -> bytes:
    """Build a framed message with CRC32."""
    if qos < QoS0 or qos > QoS2:
        raise ProtocolError("qos must be 0,1,2")
    if direction not in (0, 1):
        raise ProtocolError("direction must be 0 or 1")
    raw = encode(payload)
    hdr = struct.pack("<4sBBI", MAGIC, VERSION, (qos & 3) | (direction << 2), len(raw))
    return hdr + raw + struct.pack("<I", crc32(hdr + raw))


def validate_payload(payload: dict) -> None:
    """SiC sanity-check; raises ValidationError on impossible values."""
    for field, (lo, hi) in VALID.items():
        if field in payload:
            v = payload[field]
            if isinstance(v, (int, float)) and not (lo <= v <= hi):
                raise ValidationError("%s=%.2f outside [%s,%s]" % (field, v, lo, hi))
    # standard telemetry type must exist
    if "t" in payload and payload["t"] not in (MT_HB, MT_MTD, MT_SET, MT_ACK, MT_NAQ):
        raise ValidationError("unknown message type %r" % payload["t"])


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------
def route(payload: dict) -> str:
    """Map a framed message to its hierarchical MQTT topic."""
    t = payload.get("t")
    zone = payload.get("zone")
    idx = payload.get("idx", 1)
    if t == MT_MTD:
        return "tele/pig%d/zone%d/mtd" % (idx, zone)
    if t == MT_HB:
        return "tele/pig%d/zone%d/hb" % (idx, zone)
    if t == MT_SET:
        return "cfg/pig%d/zone%d/set" % (idx, zone)
    if t == MT_ACK:
        return "resp/pig%d/zone%d/ack" % (idx, zone)
    if t == MT_NAQ:
        return "resp/pig%d/zone%d/naq" % (idx, zone)
    return "misc/%s" % t


def zone_of(payload: dict) -> int:
    return int(payload.get("zone", 1))


def dispatch(payload: dict, handlers: dict) -> None:
    """Route a parsed payload to a typed handler; unknown types ignored."""
    t = payload.get("t")
    h = handlers.get(t)
    if h:
        h(payload)


# ---------------------------------------------------------------------------
# Minimal raw-socket MQTT v3.1.1 client (no third-party deps, full TLS-offload
# through stdlib ssl for the gateway side).  Enough to exercise the protocol
# end-to-end without a broker process: connects, publishes, pings, disconnects.
# ---------------------------------------------------------------------------
class MQTTClient:
    def __init__(self, host: str, port: int = 1883, tls: bool = False):
        self.host = host
        self.port = port
        self.tls = tls
        self.sock: socket.socket | None = None
        self._seq = 0

    def _new_sock(self) -> socket.socket:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(5.0)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s

    def connect(self, keepalive: int = 60) -> None:
        self.sock = self._new_sock()
        addr = (self.host, self.port)
        self.sock.connect(addr)
        if self.sock is None:
            raise ProtocolError("socket is None after connect")
        if self.tls:
            ctx = ssl.create_default_context()
            self.sock = ctx.wrap_socket(self.sock, server_hostname=self.host)
        client_id = "pigpulse-python-%d" % (int(time.time() * 1000) % 100000)
        conn = self._mqtt_connect(client_id, keepalive)
        self.sock.send(conn)
        resp = self._recv_frame()
        if resp is None:
            raise ProtocolError("no CONNACK from broker")
        if resp[1] != 0:
            raise ProtocolError("connect failed: %d %s" % (resp[1], self._mqtt_reason(resp)))

    def publish(self, topic: str, payload: dict, qos: int = QoS1) -> int:
        if self.sock is None:
            raise ProtocolError("not connected")
        data = frame(payload, qos=qos, direction=1)
        pkt = self._mqtt_publish(topic, data, qos)
        self.sock.send(pkt)
        if qos == 0:
            return 0
        resp = self._recv_frame()
        if resp is None:
            return 1  # timeout while waiting for PUBACK
        return resp[1]

    def subscribe(self, topic: str) -> None:
        if self.sock is None:
            raise ProtocolError("not connected")
        pkt = self._mqtt_subscribe(topic)
        self.sock.send(pkt)
        resp = self._recv_frame()
        if resp is None:
            raise ProtocolError("no SUBACK")

    def ping(self) -> None:
        if self.sock is None:
            raise ProtocolError("not connected")
        self.sock.send(self._mqtt_ping())
        resp = self._recv_frame()
        if resp is None:
            raise ProtocolError("no PINGRESP (broker died)")

    def disconnect(self) -> None:
        if self.sock is None:
            return
        self.sock.send(self._mqtt_disconnect())
        try:
            self.sock.close()
        finally:
            self.sock = None

    # ---- low level mqtt packet helpers ----

    def _recv_frame(self, timeout: float = 3.0) -> bytes | None:
        s = self.sock
        s.settimeout(timeout)
        try:
            first = s.recv(1)
            if not first:
                return None
            remaining = (first[0] >> 4) & 0x0F
            if remaining:
                buf = first + s.recv(remaining, socket.MSG_WAITALL)
            else:
                buf = first
            return buf
        except socket.timeout:
            return None

    def _mqtt_connect(self, client_id: str, keepalive: int) -> bytes:
        # MQTT CONNECT packet (3.1.1): protocol name is length-prefixed.
        #   +------+---+-------+------+----+----+
        #   | LEN  |9| "MQTT"|  4  | 3  | FLAGS | keepalive | client_id |
        #   +------+---+-------+------+----+----+
        proto_name = b"MQTT"
        proto_ver = 4  # 3.1.1
        flags = 0x02   # clean start
        payload = struct.pack(">H", len(proto_name)) + proto_name \
            + bytes([proto_ver]) + bytes([flags]) \
            + struct.pack(">H", keepalive) + client_id.encode("utf-8") + b"\x00"
        remaining = len(payload)
        header = b"\x10" + struct.pack(">H", remaining)
        return header + payload

    def _mqtt_publish(self, topic: str, data: bytes, qos: int) -> bytes:
        tlen = len(topic)
        extra = 2 if qos > 0 else 0  # packet identifier for QoS>0
        plen = 2 + tlen + extra + len(data)
        header = (0x30 | (qos & 3)) + struct.pack(">H", plen)
        pkt = header + struct.pack(">H", tlen) + topic.encode("utf-8") + data
        if qos > 0:
            self._seq += 1
            pkt = pkt[:-len(data)] + struct.pack(">H", self._seq) + data
        return pkt

    def _mqtt_subscribe(self, topic: str) -> bytes:
        qos = 1  # request QoS1 delivery for this subscribe
        self._seq += 1
        header = b"\x82" + struct.pack(">H", 4 + len(topic))
        pay = struct.pack(">H", self._seq) + topic.encode("utf-8") + bytes([qos])
        return header + pay

    def _mqtt_ping(self) -> bytes:
        return b"\x11"

    def _mqtt_disconnect(self) -> bytes:
        return b"\xE0\x00"

    def _mqtt_reason(self, connack: bytes) -> str:
        return {0: "success", 1: "unacknowledged", 2: "bad client id",
                3: "server unavailable", 4: "bad user/pass", 5: "not authorized"}.get(
                    connack[1], "unknown")
