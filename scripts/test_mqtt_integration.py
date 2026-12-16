import socket, time, subprocess, sys

PORT = 18901
proc = subprocess.Popen(["mosquitto", "-p", str(PORT)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        start_new_session=True)
try:
    for _ in range(50):
        try:
            s = socket.create_connection(("127.0.0.1", PORT), timeout=0.2)
            s.close(); break
        except OSError:
            time.sleep(0.1)
    import pigpulse_proto as P
    c = P.MQTTClient("127.0.0.1", PORT)
    c.connect()
    c.subscribe("tele/pig1/zone1/mtd")
    rc = c.publish({"t": P.MT_HB, "idx": 1, "zone": 1, "ts": int(time.time())})
    print("publish(rc=%d): PUBACK received for QoS1 telemetry" % rc)
    c.ping()
    print("ping: broker alive")
    c.disconnect()
    print("disconnect: done")
    print("INTEGRATION OK")
finally:
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
