# Tapo C200C — Factory Reset + Rebind Runbook (2026-10-21)

**Why:** the camera's recorder stopped writing at clip tp00085 (~10 h of blank
shells since), the record plan is event-mode (not the 24/7 we want), and every
management function sits behind a cloud credential owned by a friend's account.
A factory reset + rebind to Master's own TP-Link account fixes all three at
once: fresh recorder state, our credential for the local API (24/7 arming,
offload, playback), and a usable app.

**What survives the reset:** nothing on the camera (WiFi, camera account, cloud
binding, record plan — all wiped).

> **2026-11-29 correction — the "86 clips are safe on the laptop" claim was
> FALSE.** Measured on this laptop: `backend/recordings/sdcard-archive-20261021/`
> **does not exist**, and the USB card reader (`/dev/sda`) is a **0 B empty
> device** with no card inserted. The 2026-10-21 archive was either on a
> different machine or was never actually copied. **The old card's clips are
> NOT recoverable from this laptop** — and per the 2026-11-03 autopsy the card
> itself is 100% full with FAT directory damage and stopped recording on
> 2026-09-24 anyway, so it has nothing new on it to lose.

**Do not reinsert the SD card.** The old card is retired/damaged and the
camera runs cardless — Phase 4 requires a NEW high-endurance card. The Pi
does the actual recording (RTSP → `/home/pigpulse/cctv/recs/`), so a Tapo
SD card is not required for the PigPulse pipeline to work.

---

## LED status decoder (and what NOT to trust it for)

- **Solid red** — booting. Stays red >30 s = **app wedged** (what the full/corrupt
  SD card caused on every card-in).
- **Blinking red + green** — setup mode, waiting for app pairing.
- **Blinking green** — joining WiFi.
- **Solid green** — Tapo cloud reachable + device registered. Cosmetic for us.
- **Solid amber (orange)** — WiFi fine, Tapo cloud unreachable. **Was expected
  in the barn topology when the AP had no WAN; that is no longer the case
  (2026-11-29) — the Pi NATs the AP to the internet, so an amber LED now means
  a genuine problem.** At distance/dim light amber reads as red.

**Ground truth rule: judge the camera by the dashboard feed (`/cctv`) and by
`/home/pigpulse/thermal-pi/static/camera-status.json`, never by the LED.**
The camera-health probe writes a machine-readable status every 30 s; opencode
reads it. If the picture moves on `/cctv`, the camera app is alive regardless
of light color.

---

## Phase 0 — pre-flight (opencode, done before you start)

- [ ] ~~Archive of the 86 valid clips complete on the laptop~~ — **NOT DONE**
  (measured 2026-11-29: the archive directory does not exist on this laptop).
  Nothing to preserve; the card is retired. See the correction above.
- [x] opencode confirms the card can be formatted — yes, but it should be a
  **new** card, not the old one.

## Phase 1 — factory reset (barn, ~2 minutes)

1. Camera powered ON, SD card **out** (it is — the old card is retired and
   the card reader on the laptop is an empty 0 B device).
2. Rotate the lens **upward** — the reset button sits on the base next to the
   microSD slot.
3. Press and **hold** the reset button ~5–10 s until the camera chimes and
   restarts (the status light blinks red).

## Phase 2 — bind to YOUR account (needs internet WiFi, ~10 minutes)

The camera needs real internet for setup only.

> **2026-11-29 update — the hotspot step is NO LONGER needed.** The PigPulse
> AP now has real internet. The Pi runs `pigpulse-router.service` with the
> nftables table `inet pigpulse_nat`, and the upstream is on **`eth1`** (a
> Realtek USB Ethernet dongle holding `10.42.0.28/24`, default via
> `10.42.0.1`). Measured end-to-end through the nft rule with no extra
> iptables rules: a test client at `192.168.69.251` resolved `www.tapo.com`
> via the Pi's dnsmasq, got `tapo.com HTTP 302`, and
> **`eu-wap.tplinkcloud.com HTTP 200`** — the exact endpoint the camera needs
> to register with the cloud.
>
> **Trap that caused a wrong conclusion once:** native `nft` tables are
> **invisible to `iptables -t nat -S`**. The masquerade rule lives in
> `inet pigpulse_nat`; `iptables -S` showed nothing and the AP was wrongly
> judged to have no WAN. Always check `nft list table inet pigpulse_nat`.
>
> **Therefore: bind the camera on the PigPulse AP itself.** The phone and the
> camera are on the same LAN (192.168.69.0/24), which is what the Tapo app
> needs for its local handshake, and the camera gets WAN through the Pi for
> the cloud registration. Move the camera later if the app refuses the LAN
> bind — the old hotspot flow below is the fallback, not the default.

**Preferred: the PigPulse AP.**

1. Phone: join the **PigPulse** WiFi (`capstone`).
2. Camera: power ON with the reset button held ~5–10 s until it chimes and
   restarts (LED blinks red → blinks red+green = setup mode).
3. Tapo app → **+** → add device → choose the camera.
4. When the app asks to connect to the camera's network: allow it (Android
   hands the WiFi over).
5. At the WiFi-selection screen, select **PigPulse**, enter `capstone`.
   - If the app rejects a LAN-hosted setup, use the fallback: enable mobile
     data + phone hotspot, bind there, then in Phase 3 switch the camera's
     WiFi back to PigPulse.
6. **Log in / bind with the Tapo app's own account** — whatever the phone app
   is signed into (2026-11-03: the owner turned out to be the account on the
   app at bind time, **NOT** `kuroyamimori746@gmail.com` — that Gmail is only
   the Google Drive storage account).
7. **Expected:** the app shows the camera **Online** (not Offline). With the
   Pi's NAT live it *can* reach the cloud. A camera that stays Offline after
   binding means the cloud registration failed — check the Pi's WAN first
   before touching the camera.

## Phase 3 — in-app configuration (same creds as the rig, ~5 minutes)

While still in the app with the camera online:

1. **Camera Account** (⚙️ → Advanced Settings → Camera Account):
   user `pigpulse`, password `capstone` — **exactly these**, so the Pi's
   RTSP pipeline (`tapo_mjpeg_server.py`, fusion page) never blinks.
2. **ONVIF** (⚙️ → Advanced Settings → ONVIF): enable, port 2020.
3. **WiFi → PigPulse** (⚙️ → WiFi or "reconnect to another network"):
   SSID `PigPulse`, passphrase `capstone`. If the camera was bound on a
   hotspot, this is where it comes home to the barn AP.
4. Phone: keep WiFi on **PigPulse**. The camera should show **Online** — it
   now has WAN through the Pi's nft masquerade. If it shows Offline, the
   cloud registration failed: check `nft list table inet pigpulse_nat` on
   the Pi and `eu-wap.tplinkcloud.com` reachability from a client on
   192.168.69.0/24. **This "Offline is expected" note is obsolete as of
   2026-11-29** — the old "no internet in the barn" assumption was wrong.

## Phase 4 — optional local SD recording + 24/7 (barn, ~3 minutes)

> ⚠️ **Do NOT reuse the old card.** It is dying — kernel-confirmed FAT read
> failures and write-refusing sectors (the cause of the blank-file wedge),
> 100% full (63 G of 63 G, 613 MB free) and nothing recorded since
> 2026-09-24. **Phase 4 is OPTIONAL**: the PigPulse pipeline records on the
> **Pi**, not on the Tapo card, so the camera can stay cardless forever.
> Phase 4 is only for a second, camera-local copy.
>
> If you do want it: Phase 4 requires a **new high-endurance microSD**
> (SanDisk Max Endurance / Samsung PRO Endurance, 64–128 GB) — continuous
> writing is exactly what kills ordinary cards.

1. Tell opencode — it arms 24/7 continuous + circular recording via the local
   API. **Important (2026-11-03 measured):** the local API authenticates with
   the **Tapo app account password** (cloud-bound at rebind), NOT the camera
   account's password (`pigpulse`/`capstone` is RTSP-only now). On success it
   verifies by read-back and fills `~/.config/pigpulse/tapo.env` so the
   hourly offload activates.
2. Camera **unplugged** → insert the NEW SD card → power on.
3. The camera formats the card fresh and starts recording per the armed plan.
4. opencode verifies from here: stream alive, clips appearing in the record
   list, offload pulling.

**Never format the old card** — it holds ~150 pre-Oct-21 chunks (38 G) that
were never archived to this laptop.

> **2026-11-29 update:** that instruction to "copy them off the Pi's USB
> reader first" is **no longer actionable** — the old card is not present on
> either machine. Measured on the Pi: `lsblk` shows only `mmcblk0` (the Pi's
> own 29.7 GB boot card) plus `zram0`, and `lsusb` lists only the RTL8188CUS
> WLAN dongle and the RTL8153 Ethernet dongle — **no USB card reader and no
> inserted card**. The laptop's `/dev/sda` is likewise a 0 B empty reader. So
> there is nothing to copy off before formatting; the old card's contents are
> only reachable if the physical card is re-inserted somewhere with a working
> reader. The card is retired either way: it was 100% full with FAT directory
> damage and stopped recording on 2026-09-24. **Phase 4 therefore needs a NEW
> high-endurance card**, and the old card should not be reformatted for reuse
> in the camera.

---

## Rollback / failure notes

- Setup WiFi step fails repeatedly → do the bind on any home/internet WiFi,
  travel the camera to the barn, then in the app: device offline →
  "reconnect to a different network" → PigPulse (phone on PigPulse).
- Camera won't join PigPulse → it enters AP-recovery (broadcasts `Tapo_...`):
  re-run the WiFi switch from the app; nothing is lost.
- Fusion page shows "CCTV offline" after the move → wait ~60 s (auto-
  reconnect retries every 3 s), then reload the page once.

---

## 2026-11-03 update — old card retired; camera runs cardless

Autopsy of the original SD card (read on the Pi's USB card reader, mounted
**read-only**, 235 files):

- **100% FULL:** 63G used of 63G (613 MB free) — the card had no room at all,
  which is why every card-in wedged the camera app at boot.
- **FAT directory damage:** 96 of 235 names are mangled (`xxxxxxxx_000000_tp00NNN.mp4`), newest entries all share one frozen mtime
  (2026-09-22 23:33). Sample reads still succeed — the read side is
  intermittently healthy; the filesystem metadata is not trustworthy.
- **Nothing recorded after 2026-09-24.** The 2026-10-21 laptop archive
  (99 files, 25G, clips tp00000–tp00085 + .pic frames) was believed to cover
  the usable history — **but see the 2026-11-29 correction above: that archive
  is NOT on this laptop.** The claim "already covers the usable history" is
  unverified here; the clips may exist on another machine, or may never have
  been copied at all.
- **Decision (final):** card stays OUT of the camera. Cardless operation is
  proven stable (feed uninterrupted for hours; relay watchdog recovers any
  stall within ~15 s). Replacement when ready: new high-endurance card
  (SanDisk Max Endurance / Samsung PRO Endurance, 64–128 GB).
  ~150 pre-Oct-21 chunks (38G) remain unarchived on the card itself — they are
  only reachable by re-inserting the physical card into a working reader
  (neither this laptop nor the Pi currently has one attached).

---

## 2026-11-29 update — Camera Account + ONVIF restored **without the app** (local API)

Phase 3 can now be done remotely over the LAN. Measured end-to-end on
2026-11-29 10:33 (C200C, fw `1.5.7 Build 260918`), after the camera had been
rebound to `stoiccc03@gmail.com` but still had **no camera account** and
**554/2020 closed**.

### What the failure actually was

- `getThirdAccount` (`user_management.third_account`) returned
  `enabled: "on"` but `username: ""` and `ciphertext: ""` — the account object
  existed, the credentials did not. RTSP only starts once a real third account
  is written.
- `executeFunction` answering `-40209` on a method means **the firmware does
  not support that method name** (confirmed by the reverse-engineered
  `python-tapo-local` client and the tapo-monitoring field notes). It is **not**
  an authentication failure — do not chase the password because of it.
- The `public_key` returned by `getThirdAccount` is the **onboarding / Wi-Fi**
  key (it changes on every device reset). Encrypting the camera-account
  password with it **stores successfully and still returns 401 on RTSP** —
  measured. The RTSP daemon decrypts the third-account ciphertext with the
  **static key scraped from the Tapo APK**.

### Correct key (public — safe to publish)

Source: `kennedn/tapo-onboarding`, `pubkey_third_account.pem`; identical to the
key in `JurajNyiri/pytapo` issue #24.

```
-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQC4D6i0oD/Ga5qb//RfSe8MrPVI
rMIGecCxkcGWGj9kxxk74qQNq8XUuXoy2PczQ30BpiRHrlkbtBEPeWLpq85tfubT
UjhBz1NPNvWrC88uaYVGvzNpgzZOqDC35961uPTuvdUa8vztcUQjEZy16WbmetRj
URFIiWJgFCmemyYVbQIDAQAB
-----END PUBLIC KEY-----
```

### Procedure (TPAP local session)

Log in with username `admin` and the **Tapo cloud account password** (not the
camera-account password). `pytapo(..., transportMethod="tpap")`.

1. **Third-Party Compatibility** — read it, then enable it if off:
   - `getThirdPartyCompatibility` → `{"local_ctrl":{"name":["third_party_setting"]}}`
   - `setThirdPartyCompatibility` → `{"local_ctrl":{"third_party_setting":{"enabled":"on"}}}`
   - Read back and confirm `enabled: "on"`.
2. **Enable the account slot:**
   - `setAccountEnabled` → `{"user_management":{"set_account_enabled":{"enabled":"on","secname":"third_account"}}}`
3. **Write the credentials** (`passwd` = **uppercase** MD5 hex; `ciphertext` =
   base64 of `RSA/PKCS#1 v1.5` over the **plaintext password** with the key above):
   - `changeThirdAccount` → `{"user_management":{"change_third_account":{"secname":"third_account","passwd":"<MD5>","old_passwd":"","ciphertext":"<B64>","username":"pigpulse"}}}`
   - On an existing account, send `verifyThirdAccount` with the current
     credentials first (same shape, `verify_third_account`).
4. **Read back:** `getThirdAccount` must show `username: "pigpulse"` and a
   172-character `ciphertext`. 554 and 2020 open immediately.

### Reboot caveat (measured twice)

`reboot()` (`device_reboot`) is accepted, but on this firmware the camera can
come back with **WiFi associated and the IP stack dead** (ARP `INCOMPLETE`,
443/554 closed, `connected time` never resets). Recover from the Pi's AP side:

```bash
sudo iw dev wlan0 station del 18:69:45:fb:d4:be
```

The camera re-associates with a fresh DHCP lease and becomes reachable in
~20 s. This was required both times; it is not optional.

### Verification

```bash
# from the Pi
ffprobe -rtsp_transport tcp -v error -select_streams v:0 \
  -show_entries stream=codec_name,width,height,avg_frame_rate -of default=nw=1 \
  rtsp://pigpulse:capstone@192.168.69.2:554/stream1
# measured: h264 1920x1080 15/1
```

`/etc/pigpulse/cctv.env` already carries `TAPO_RTSP_USER=pigpulse` /
`TAPO_RTSP_PASS=capstone`, so no Pi-side change is needed. After the account
was written, `pigpulse-rtsp-recorder` resumed within one restart and
`rec-status.json` went `STALL` → `OK` ("CCTV recording normally").
