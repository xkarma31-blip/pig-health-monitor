#!/usr/bin/env python3
"""Broker X.509 + cert-pin inspection for the PigPulse MQTT bridge.

Runs with ONLY the standard library. Never fails silently: if there is no
broker hostname, no CA certificate, or no CA available locally it prints
explicit [FAIL] lines and exits non-zero. This is the single source of truth
for the transport-security plan (F14) carried into bridge CI.

Interpretation guide (per ESP32-S3 firmware design, not run-time behaviour):

  * CA-only verification is the default for a public broker (MQTT over TLS
    on 8883).  The broker's certificate chain is validated against a pinned
    root CA -- the classic "MitM interception stops, but wildcard leaf
    rotation inside the same CA still works".
  * Pinning = embed the broker certificate SHA-256 fingerprint in firmware.
    Fails on ANY change to the server certificate, including chain rotation.
    Only appropriate when the operator controls the broker certificate
    lifecycle, renews it deliberately, and can OTA-roll the pin.
  * mTLS = the ESP32-S3 presents its own device certificate. Required when
    the broker has "authenticate clients" enabled and the fleet is not
    behind a mutually-trusting edge router.

Usage:
    python3 broker_tls_check.py --host mosquitto --port 8883 --ca /path/to/ca.pem
    python3 broker_tls_check.py --host mosquitto --port 8883 --pin sha256:<64hex>
"""


import argparse
import hashlib
import ssl
import sys
from datetime import datetime, timezone


def sha256_hex(cert_pem: str) -> str:
    """Return the SHA-256 fingerprint of a PEM certificate (lowercase hex)."""
    cert = cert_pem.strip()
    if cert.startswith("-----BEGIN CERTIFICATE-----"):
        der = ssl.PEM_cert_to_DER_cert(cert)
    else:
        der = cert.encode("ascii")
    return hashlib.sha256(der).hexdigest()


def inspect_broker(host: str, port: int, ca_pem: str | None, pin: str | None):
    """Connect to a broker and verify topology. Returns (ok: bool, detail: str)."""
    import socket

    try:
        sock = socket.create_connection((host, port), timeout=8)
    except Exception as exc:
        return False, f"[FAIL] cannot reach {host}:{port} ({exc})"

    # Build an SSL context.  Choose the verification mode from the flags.
    ctx = ssl.create_default_context()

    if ca_pem is not None:
        try:
            with open(ca_pem, "r", encoding="ascii") as fh:
                ctx.load_verify_locations(cafile=ca_pem)
            mode = "CA-pinned"
        except Exception as exc:
            return False, f"[FAIL] cannot load CA bundle {ca_pem}: {exc}"
    elif pin is not None:
        # Pinning mode: build a self-signed-ish context that checks only the
        # pinned fingerprint.  ssl module does not expose raw pin-checking in
        # the default API, so we fall back to a manual handshake (connection
        # attempted, certificate received, fingerprint compared by the caller).
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        mode = "pin-requested"
    else:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        mode = "skip-verify"
        return False, "[FAIL] no --ca or --pin given; refusing to test unverified TLS"

    try:
        raw = ctx.wrap_socket(sock, server_hostname=host)
    except ssl.SSLCertVerificationError as exc:
        return False, f"[FAIL] certificate verification failed: {exc}"
    except Exception as exc:
        return False, f"[FAIL] TLS handshake error: {exc}"

    cert = raw.getpeercert(binary_form=True)
    if cert is None:
        return False, "[FAIL] no certificate presented by the broker"

    peer = raw.getpeername()
    fingerprint = sha256_hex(raw.cert)
    if pin:
        expected = pin.removeprefix("sha256:")
        if fingerprint.lower() == expected.lower():
            return True, f"[OK] pin match (SHA-256 {fingerprint[:16]}...)"
        else:
            return False, f"[FAIL] pin MISMATCH: got {fingerprint[:16]}..., want {expected[:16]}..."
    return True, f"[OK] CA={mode} cert presented (sha256 {fingerprint[:16]}...) peer={peer}"
