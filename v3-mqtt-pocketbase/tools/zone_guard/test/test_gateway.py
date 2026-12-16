#!/usr/bin/env python3
"""End-to-end tests for the PigPulse zone_guard OpenResty gateway.

Starts nothing: the caller (selftest.sh) provisions ValKey and OpenResty.
Uses only the Python standard library.
"""

import concurrent.futures
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("ZP_BASE", "http://127.0.0.1:18080")
SECRET = os.environ.get("ZP_SECRET", "zone-guard-test-secret")
VPPORT = os.environ.get("ZP_VALKEY_PORT", "6399")

PASSED = 0
FAILED = 0
FAILURES = []


def check(name, cond, detail=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  PASS  {name}")
    else:
        FAILED += 1
        FAILURES.append(name)
        print(f"  FAIL  {name}" + (f"  [{detail}]" if detail else ""))


def token(device):
    return device + ":" + hmac.new(
        SECRET.encode(), device.encode(), hashlib.sha256
    ).hexdigest()


def call(method, path, obj=None, device=None, raw=None, timeout=15):
    data = None
    headers = {}
    if raw is not None:
        data = raw.encode()
        headers["Content-Type"] = "application/json"
    elif obj is not None:
        data = json.dumps(obj).encode()
        headers["Content-Type"] = "application/json"
    if device:
        headers["Authorization"] = "Bearer " + token(device)
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode()
            return resp.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            return exc.code, json.loads(body)
        except json.JSONDecodeError:
            return exc.code, {"raw": body}


def post(payload, device):
    return call("POST", "/api/gate/ingest", payload, device=device)


def vk(*args):
    proc = subprocess.run(
        ["valkey-cli", "-p", VPPORT, *args],
        capture_output=True,
        text=True,
        timeout=5,
    )
    return proc.stdout.strip()


def reading(device, zone, seq, temp, event_id=None, boots=1):
    return {
        "device_id": device,
        "zone_id": zone,
        "seq": seq,
        "boots": boots,
        "event_id": event_id or f"{device}-{seq}-{os.urandom(4).hex()}",
        "ts": int(time.time()),
        "temp": temp,
    }


def warm(device, zone, count=25, base=38.0, amp=0.02, start=1):
    for i in range(count):
        status, body = post(
            reading(device, zone, start + i, round(base + amp * (i % 10), 2)),
            device,
        )
        if status != 200 or body.get("status") != "accepted":
            raise AssertionError(f"warmup failed at {i}: {status} {body}")
    return count


def zone_alerts(zone):
    status, body = call("GET", "/api/gate/alerts?limit=100", device="admin")
    if status != 200:
        return []
    return [a for a in body.get("alerts", []) if a.get("zone") == zone]


def main():
    print(f"zone_guard e2e against {BASE} (valkey :{VPPORT})")

    print("\n[1] transport and auth")
    status, body = call("GET", "/health")
    check("health is open and ok", status == 200 and body.get("status") == "ok", f"{status} {body}")

    status, body = call("POST", "/api/gate/ingest", reading("anon", "Z1", 1, 38.0))
    check("missing token rejected", status == 401, f"{status} {body}")

    bad = "anon:" + "0" * 64
    req = urllib.request.Request(
        BASE + "/api/gate/ingest",
        data=json.dumps(reading("anon", "Z1", 2, 38.0)).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + bad},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=5)
        status, body = 200, None
    except urllib.error.HTTPError as exc:
        status, body = exc.code, {"code": exc.code}
    check("bad signature rejected", status == 401, f"{status} {body}")

    status, body = post(reading("devB", "Z1", 1, 38.0), "devA")
    check("token/body device mismatch rejected", status == 401, f"{status} {body}")

    print("\n[2] payload validation")
    status, body = post(
        {"device_id": "devB", "zone_id": "Z1", "seq": 1, "boots": 1,
         "event_id": "bad-json-event", "ts": int(time.time())},
        "devB",
    )
    check("missing temp rejected", status == 400 and body.get("error") == "invalid_temp", f"{status} {body}")

    status, body = post(
        {**reading("devB", "Z1", 2, 999.0), "event_id": "hot-temp"},
        "devB",
    )
    check("out-of-range temp rejected", status == 400, f"{status} {body}")

    status, body = post(
        {**reading("devB", "Z1", 3, 38.0), "ts": int(time.time()) + 3600,
         "event_id": "future-ts"},
        "devB",
    )
    check("future timestamp rejected", status == 400 and body.get("error") == "future_ts", f"{status} {body}")

    status, body = call(
        "POST", "/api/gate/ingest", raw="{not json", device="devB"
    )
    check("malformed JSON rejected", status == 400 and body.get("error") == "invalid_json", f"{status} {body}")

    print("\n[3] baseline and dedup (Z1)")
    warm("warm-1", "Z1", 25, 38.0)
    zcard_before = int(vk("ZCARD", "zp:zone:Z1:samples") or 0)
    check("Z1 baseline has 25 samples", zcard_before == 25, f"ZCARD={zcard_before}")

    status, body = post(
        reading("warm-1", "Z1", 26, 38.2, event_id="warm-1-26"),
        "warm-1",
    )
    check("new distinct event accepted", status == 200 and body.get("state") == "NORMAL", f"{status} {body}")

    status, body = post(
        reading("warm-1", "Z1", 26, 38.2, event_id="warm-1-26"),
        "warm-1",
    )
    check("duplicate event id is a no-op", status == 200 and body.get("status") == "duplicate", f"{status} {body}")
    zcard_after = int(vk("ZCARD", "zp:zone:Z1:samples") or 0)
    check("duplicate did not add a sample", zcard_after == zcard_before + 1, f"{zcard_before} -> {zcard_after}")

    status, body = post(reading("warm-1", "Z1", 0, 38.0, event_id="stale-seq"), "warm-1")
    check("stale sequence rejected", status == 200 and body.get("status") == "stale", f"{status} {body}")

    status, body = post(reading("warm-1", "Z1", 26, 38.3, event_id="seq-clash"), "warm-1")
    check("same seq different event rejected", status == 409, f"{status} {body}")

    print("\n[4] sustained fever detection (Z1)")
    states = []
    alert_flags = []
    for i in range(1, 6):
        status, body = post(reading("hot-1", "Z1", i, 41.0, event_id=f"hot-1-{i}"), "hot-1")
        if status != 200:
            raise AssertionError(f"hot sample {i} failed: {status} {body}")
        states.append(body.get("state"))
        alert_flags.append(bool(body.get("alert")))
        if i <= 3:
            print(f"    hot sample {i}: state={body.get('state')} alert={body.get('alert')} z={body.get('z')}")
    check("first elevation is ELEVATED", states[0] == "ELEVATED", str(states))
    check("three consecutive readings confirm FEVER", states[2] == "FEVER", str(states))
    check("fourth hot reading stays FEVER", states[3] == "FEVER", str(states))
    check("alert fires exactly once, on confirmation", alert_flags == [False, False, True, False, False], str(alert_flags))

    alerts_z1 = zone_alerts("Z1")
    check("exactly one alert raised for Z1", len(alerts_z1) == 1, f"count={len(alerts_z1)}")
    if alerts_z1:
        a = alerts_z1[0]
        check("alert carries zone/temp/z", a.get("zone") == "Z1" and a.get("temp") == 41.0
              and a.get("z") is not None, json.dumps({k: a.get(k) for k in ("zone", "temp", "z", "delta")}))

    print("\n[5] hysteresis clear (Z1)")
    for i in range(1, 5):
        status, body = post(reading("cool-1", "Z1", i, 38.2, event_id=f"cool-1-{i}"), "cool-1")
        if status != 200:
            raise AssertionError(f"clear sample {i} failed: {status} {body}")
        if i == 3:
            check("three clear readings return to NORMAL", body.get("state") == "NORMAL", body.get("state"))

    print("\n[6] second zone and re-alert (Z2)")
    warm("warm-2", "Z2", 25, 38.1)
    states2 = []
    for i in range(1, 4):
        status, body = post(reading("hot-2", "Z2", i, 41.2, event_id=f"hot-2-{i}"), "hot-2")
        if status != 200:
            raise AssertionError(f"Z2 hot sample {i} failed: {status} {body}")
        states2.append(body.get("state"))
    check("Z2 confirms FEVER on third reading", states2[2] == "FEVER", str(states2))
    check("Z2 raises its own alert", len(zone_alerts("Z2")) == 1, f"count={len(zone_alerts('Z2'))}")

    print("\n[7] concurrency: one alert, not ten (Z3)")
    warm("warm-3", "Z3", 25, 38.05)

    def burst(i):
        return post(reading(f"c{i:02d}", "Z3", i, 41.0, event_id=f"c{i:02d}-{i}"), f"c{i:02d}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(burst, range(1, 11)))
    codes = [s for s, _ in results]
    check("all 10 concurrent readings accepted", all(s == 200 for s in codes), str(codes))
    check("concurrent burst reaches FEVER", any(b.get("state") == "FEVER" for _, b in results))
    check("concurrent burst raises exactly one alert", len(zone_alerts("Z3")) == 1,
          f"count={len(zone_alerts('Z3'))}")

    print("\n[8] queries and ValKey state")
    status, body = call("GET", "/api/gate/zones", device="admin")
    check("zones endpoint lists Z1/Z2/Z3", status == 200 and body is not None and body.get("count") == 3,
          f"{status} {body and body.get('count')}")
    zones = {z["zone"]: z for z in body.get("zones", [])} if body else {}
    check("Z1 is NORMAL after hysteresis", zones.get("Z1", {}).get("state") == "NORMAL",
          zones.get("Z1", {}).get("state"))
    check("Z2 is FEVER", zones.get("Z2", {}).get("state") == "FEVER")
    check("Z3 is FEVER", zones.get("Z3", {}).get("state") == "FEVER")

    status, body = call("GET", "/api/gate/alerts?limit=100", device="admin")
    check("alerts endpoint returns 3", status == 200 and body.get("count") == 3, f"{status} {body.get('count')}")

    z1_n = int(vk("ZCARD", "zp:zone:Z1:samples") or 0)
    z2_n = int(vk("ZCARD", "zp:zone:Z2:samples") or 0)
    z3_n = int(vk("ZCARD", "zp:zone:Z3:samples") or 0)
    check("Z1 sample count is 35", z1_n == 35, str(z1_n))
    check("Z2 sample count is 28", z2_n == 28, str(z2_n))
    check("Z3 sample count is 35", z3_n == 35, str(z3_n))
    check("device cursor persisted",
          vk("HGET", "zp:dev:warm-1:last", "seq") == "26",
          vk("HGET", "zp:dev:warm-1:last", "seq"))

    print("\n[9] per-device rate limit")
    codes = []
    for i in range(1, 36):
        status, _ = post(reading("flood", "Z9", i, 38.0, event_id=f"flood-{i}"), "flood")
        codes.append(status)
    check("rate limiter rejects the overflow", 429 in codes, f"statuses={codes[-5:]}")
    check("overflow did not add samples beyond burst", int(vk("ZCARD", "zp:zone:Z9:samples") or 0) <= 31,
          vk("ZCARD", "zp:zone:Z9:samples"))

    print("\n" + "=" * 60)
    print(f"RESULT: {PASSED} passed, {FAILED} failed")
    if FAILURES:
        for name in FAILURES:
            print(f"  - {name}")
        return 1
    print("All zone_guard gateway checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())