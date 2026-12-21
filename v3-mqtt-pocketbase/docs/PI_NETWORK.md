# PigPulse Edge Network — Pi 4B Uplink, AP & NAT (2026-12-18)

Prepared for the capstone documentation set. Every value below was measured on the
live rig (2026-12-17/18), not copied from a spec sheet. Where something is
unknown or unverified, it says so.

## 1. Network topology (as built, after 2026-12-18 fix)

```
                 GFiber (192.168.254.254)
                        │
        ┌───────────────┼────────────────┐
        │               │                │
   laptop wlo1      (GFiber AP)      (other clients)
   192.168.254.121  192.168.254.177 = Pi wlan1 (DEAD uplink)
   (the laptop has internet)
        │
        │  USB/Ethernet tether — NM "Shared" mode
        │  laptop 10.42.0.1/24, NAT (10.42.0.0/24 → GFiber)
        ▼
   Pi eth1 10.42.0.29/24  (metric 40, static-ish via NM DHCP)
   Pi eth0 DOWN
        │
   Pi (PigPulse edge)
   ├─ wlan0 = AP "PigPulse"  192.168.69.1/24   (barn LAN)
   │    ├─ dnsmasq: DHCP 192.168.69.2–.100, DNS, GW/DNS = 192.168.69.1
   │    ├─ clients: 192.168.69.2 = Tapo CCTV · 192.168.69.15 = ESP32-S3 mic
   │    └─ NAT: 192.168.69.0/24 → eth1 (MASQUERADE)  ← NEW 2026-12-18
   └─ wlan1 = RTL8192CU USB dongle → GFiber (BROKEN, see §4)
```

The laptop reaches the Pi two ways:
- **Ethernet tether**: laptop `10.42.0.1` ↔ Pi `10.42.0.29` (NM shared mode, `10.42.0.0/24`). Route `192.168.69.0/24 via 10.42.0.29` is re-added by `/etc/NetworkManager/dispatcher.d/70-pigpulse-pi-route` on every link-up.
- **Wi-Fi**: laptop scans/associates to `PigPulse` directly.
- **Tailscale**: laptop `100.101.128.28` ↔ Pi `100.69.139.63` (direct, `pigpulse@` key auth).

## 2. Device addressing

| Device | Interface | Address | Notes |
|---|---|---|---|
| Laptop | `wlo1` | 192.168.254.121/24 | GFiber, default route metric 600 |
| Laptop | `enxc8a36262b0ba` ("Wired connection 1") | 10.42.0.1/24 | NM shared; NAT for `10.42.0.0/24` |
| Pi | `eth1` | 10.42.0.29/24 | metric 40 (preferred) |
| Pi | `wlan0` (AP) | 192.168.69.1/24 | `hostapd`, ch 6, WPA2 |
| Pi | `wlan1` (USB) | 192.168.254.177/24 | metric 50; **no working internet** |
| CCTV Tapo | `wlan0` client | 192.168.69.2 (DHCP reservation) | RTSP |
| ESP32-S3 mic | `wlan0` client | 192.168.69.15 (DHCP reservation) | TCP :9090 to Pi |

## 3. What was broken, and why the Pi "had no internet"

Found 2026-12-17/18 during a live diagnosis (pings and counters, not spec sheets):

1. **The Pi is not, and never was, an internet router by default.** The AP was
   designed as an isolated barn LAN: `ip_forward=1` was set, but there was **no
   MASQUERADE** for `192.168.69.0/24` and no FORWARD rules — so AP clients had
   no path out, and the Pi's own traffic depended entirely on its uplink.
2. **The preferred uplink (GFiber via `wlan1`) is dead.** DHCP lease is granted
   (`192.168.254.177` via `192.168.254.254`), but `ping 8.8.8.8` via wlan1 =
   **100 % loss**, `curl` fails, and the radio logs ~**197,585 discarded
   packets**. The laptop on the same GFiber network works fine, so the ISP is
   up; the dongle/GFiber-AP path is what fails (see §6).
3. **DNS was stale and self-referential.** `/etc/pigpulse/wan-resolv.conf`
   listed `192.168.1.1` (no such host on this network; the GFiber gateway is
   192.168.254.254) and `192.168.69.1` (the Pi itself → looped back through
   dnsmasq with no working upstream). Name resolution timed out for everything,
   so even routes that existed looked "dead".
4. **Default route preferred the dead link** (`wlan1` metric 50 < `eth1`
   metric 100), so the Pi's own traffic black-holed into wlan1.
5. The laptop only NATs `10.42.0.0/24`, so it would not have carried
   `192.168.69.0/24` traffic for AP clients either.

## 4. Known-open issue: the GFiber dongle (`wlan1`)

Measured, not theorised:

- RTL8192CU USB adapter, SSID `GFiber_E9BD4`, holds a DHCP lease, RSSI −45 dBm,
  but **zero traffic passes**; driver logs massive discards.
- `pigpulse-uplink-split.service` (5 GHz hotspot → farm-router fallback logic)
  runs and configures `wlan1` as the preferred default (metric 50).
- Hostapd AP itself is fine (`wlan0`, ch6, `pigpulse-ap`/hostapd `state=ENABLED`).
- The AP association is up — this is a data-plane/association-permission problem
  on the GFiber side or a dying dongle, **not** a PigPulse software bug.
- Until GFiber is fixed (router client isolation? MAC blocking? dongle failure?
  — check the GFiber app/router client list, or re-seat/replace the dongle), the
  Pi uses the laptop tether as its uplink (metric 40) and everything works.

## 5. The fix applied (2026-12-18), recorded for repeatability

All changes are idempotent and persisted:

1. **NAT** — `iptables -t nat -A POSTROUTING -s 192.168.69.0/24 -o eth1 -j MASQUERADE`
   (added via `/usr/local/sbin/pigpulse-ap-nat-apply`, run by
   `pigpulse-ap-nat.service` oneshot at boot; `iptables-persistent` not used).
2. **Forwarding** — `FORWARD -i wlan0 -o eth1 -j ACCEPT` and the matching
   `ESTABLISHED,RELATED` rule on the return path. `net.ipv4.ip_forward=1` was
   already persisted (`/etc/sysctl.d/90-pigpulse-router.conf`, `99-pigpulse-forward.conf`).
3. **DNS** — `/etc/pigpulse/wan-resolv.conf` now lists `10.42.0.1` (laptop DNS),
   then `1.1.1.1` and `8.8.8.8` as fallbacks. dnsmasq serves AP clients from the
   same file, so phones/ESP32-adjacent laptops on the AP now resolve.
4. **Route preference** — `eth1` route metric `40` (was 100), so the working
   tether wins over the dead wlan1 (metric 50). AP default route is unaffected.
5. **Old DNS backup** kept as `/etc/pigpulse/wan-resolv.conf.bak-<timestamp>`.

### Verification (same day)

| Check | Result |
|---|---|
| `ping -I 192.168.69.1 10.42.0.1` | 0 % loss, ~15 ms |
| `ping -I 192.168.69.1 1.1.1.1` | 0 % loss (TTL 56) |
| `curl --interface 192.168.69.1 https://ifconfig.me` | `180.190.6.56` (GFiber public IP) |
| `tcpdump` on laptop `enxc8a36262b0ba` | Pi's packets arrive **SNATed to 10.42.0.29** → laptop forwards → GFiber NAT |
| NAT rule on Pi | present; per-packet SNAT confirmed on the wire |
| dnsmasq upstream | `10.42.0.1` (resolves names, returns v4/v6) |
| Route: `ip route get 1.1.1.1` | `via 10.42.0.1 dev eth1` |

**End-to-end AP-client test still pending** (needs a phone/laptop joined to the
`PigPulse` SSID): browse any site — expected to work via Pi → tether → GFiber.

## 6. Operating rules & caveats

- The AP now **does** provide internet through the laptop tether. Do not leave
  the laptop asleep with the barn dependent on it — the Pi still has **no
  independent uplink**.
- GFiber (`wlan1`) is untrusted/dead until router-side or hardware fix; if it
  recovers, raise `eth1` metric back above 50 (`nmcli con mod "Wired connection 1"
  ipv4.route-metric 100`) if you prefer GFiber to win.
- `pigpulse-uplink-split` still manages `wlan1`; it may re-add the wlan1 default
  route on restart — harmless while metric 40 keeps eth1 preferred.
- Tailscale is unaffected (`tailscale0`, own routing table 52 + fwmark rules).
- All barn telemetry paths are unchanged: Pi → MQTT → laptop bridge → PocketBase.
  This change does not touch the data path; it only opens internet egress.
- Security: AP clients now reach the internet, pilot data can leave the barn —
  intended for operator convenience; if isolation is ever required again, drop
  the MASQUERADE rule (`iptables -t nat -D POSTROUTING -s 192.168.69.0/24 -o eth1 -j MASQUERADE`).

## 7. What to repair next (not done, needs a decision)

1. **GFiber path** — check the GFiber router (client list / MAC filter / AP
   isolation / DHCP), or replace the RTL8192CU dongle; or re-aim/re-seat it.
   Without it, internet for the barn depends on the laptop being awake.
2. **Laptop NAT scope** — optionally add `-s 192.168.69.0/24` MASQUERADE on the
   laptop too (belt-and-braces; harmless duplicate) if you want the laptop to
   carry AP traffic even with the Pi's rule removed.
3. **AP client allow-listing** — consider MAC ACLs or a captive portal if the barn
   Wi-Fi ever hosts untrusted devices (it currently serves the barn rig only).
