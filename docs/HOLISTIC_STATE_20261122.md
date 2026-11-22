# PigPulse — Holistic, Homeostatic State Audit

> **Date:** 2026-11-22 (Sun) · **Auditor:** OpenCode session
> **Grounding rule:** every claim below comes from a command run on the local
> repo or (for the Pi) the **last verified readout 2026-11-21 13:08 PST**.
> The Pi is **offline today** (all paths failed), so no live Pi claim is made.
> Where the Pi state matters, it is labelled `LAST VERIFIED` or `UNVERIFIED NOW`.

---

## 0. EXECUTIVE SUMMARY

| Question | Answer (grounded) |
|---|---|
| Is the Pi reachable right now? | **NO** — `10.42.0.28`, `100.69.139.63`, `192.168.69.1` all fail; Funnel times out. Expected: devices deployed with no internet. |
| Was the rig healthy at last contact? | **YES** — 2026-11-21 13:08: all 10 core services active, AP `PigPulse` on the built-in radio, gateway `192.168.69.1`, WAN dongle on GFiber, classifier up, thermal/mic/CCTV live, Funnel 200. |
| Is the repo healthy? | **YES** — 136 backend tests pass, 6 frontend tests pass, `npm run ci:backend` clean, pre-commit secret scanner in place. |
| Is anything uncommitted? | **7 modified + 3 untracked files** — these are **real fixes** (dashboard stale-mic guard, firmware MQTT packet budget hardening, app a11y, dated reports), NOT stales. **Preserve them.** |
| Is there stale data to remove? | **Yes — proposal in §8. Nothing deleted.** Explicit approval required before any deletion. |
| Biggest remaining risks | Physical: ESP 5 V supply (15 reboots/day); camera re-association; two SD cards unlabeled; WAN dongle flaky. Software: cloud-sync never fully validated end-to-end (CANON §6 #1). |

---

## 1. THE SYSTEM IN ONE PARAGRAPH

PigPulse is a **TinyML multimodal barn monitor**: an ESP32-S3 with an INMP441 mic + SHT45 air sensor streams 48 kHz PCM over TCP and telemetry over MQTT; an MLX90640 32×24 IR array on the Pi produces drift-corrected zone-based fever verdicts; a Tapo C200C supplies MJPEG video + camera audio; a Raspberry Pi 4B (Rev 1.2) hosts a standalone `PigPulse` Wi-Fi AP, Mosquitto, PocketBase, a local bridge, a cough classifier, a portal, and a soak collector. An Expo/React Native app (Android APK) reads PocketBase over Tailscale and shows live thermal, CCTV, mic audio, alerts with CCTV frames, and a classifier panel. Firebase was **retired** in Sept 2026; MQTT + PocketBase is the only live backend.

---

## 2. HARDWARE (grounded from CANON §2.5 — device readouts)

| Component | Role | Status at last contact |
|---|---|---|
| **Raspberry Pi 4B Rev 1.2** | edge hub: AP, PB, bridge, thermal, classifier | booted, serving; 3.7 GiB RAM, ~577 MB free, load spike from my diagnostics had settled to ~30% PB CPU |
| **MLX90640** (I²C on Pi) | thermal 32×24 = **768 px** | live, `ok=True`, HYPERTHERMIA verdict; **intermittent** — I²C drops and recovers (§0.1) |
| **ESP32-S3 `s3-mic-01`** | the ONLY mic; TCP:9090 audio + MQTT telemetry + SHT45 | connected at last contact; **~15 reboots on 2026-11-21**, reset reason `br:0` = POWERON → **supply dropout, not brownout**; RSSI −42 = RF fine |
| **GY-SHT45** (I²C on ESP) | barn temp/RH → THI | live, 36 °C / 61 % / THI 88.5; the historical zeros were a JSON/truncation bug, fixed |
| **Tapo C200C** | 800×450 CCTV + RTSP audio | server up; camera dropped off the AP at end of session → CCTV 503 until it re-associates |
| **USB WAN dongle** (`rtl8192cu`) | venue Wi-Fi uplink | flaky/RF-dead historically; at 13:08 it **did** associate to GFiber (`192.168.254.127`) — use at your own risk |
| **ESP32-D0WD**, **Pi-GPIO INMP441** | legacy | ☠️ decommissioned — do not resurrect |

---

## 3. THE DATA FLOW (CANON §2, verified)

```
PI EDGE (AP PigPulse 192.168.69.0/24)
 MLX90640 ──I2C──> web_server :8080 (HTTPS) ──> /data, /cctv, /ambient, /esp/*
 ESP32-S3 ──TCP:9090──> esp_audio_ingest ──> classifier + phone audio
          ──MQTT──> mosquitto :1883 ──> local_bridge ──> PocketBase :8090
 Tapo CCTV ──RTSP──> ffmpeg ──> tapo_mjpeg :8091 ──proxied by :8080 /cctv
 hostapd + dnsmasq + pigpulse-ap-static-ip (192.168.69.1)
 pigpulse-soak ──> soak.db (autonomous, records even with Wi-Fi down)
        │  cloud_sync.py (ON LAPTOP) ships synced=false rows
        ▼
LAPTOP: PocketBase :8090, OpenResty :80, readonly proxy :8099, Tailscale Funnel
        │
        ▼
EXPO APP (Android) ──Tailscale PB + Funnel /live──> phone
```

**MQTT contract** (`PigMqttTopics.h`): `pig/{deviceId}/{telemetry,alerts,status,commands,response}`. The `pig/+/audio` topic has **no publisher** — orphaned contract (CANON §6 #6).

**PocketBase migrations** are the only safe schema path — PB 0.24 silently drops unknown fields; this cost the whole `audio_events` stream once and 7 thermal keys another time (CANON §2.3).

---

## 4. EACH SUBSYSTEM — WHAT IT DOES, HOW TO CHECK IT

### 4.1 Thermal (`backend/thermal-pi/`)
- `web_server.py` — HTTPS dashboard, `/data` (768 pixels + stats), `/cctv`, `/ambient`, `/esp/*`; corrupt-frame guard rejects implausible I²C reads.
- `radiometry.py` — **the research core**: per-pixel drift compensation (clamped, reference region), rolling baseline, zone extraction, fever verdict (`WARMUP|NORMAL|SUSPECT|FEVER|HYPERTHERMIA`), `heatStressCon` when THI ≥ 78 (Jia et al. 2020 humidity/ambient model). Baseline needs 3 animals for `herdRefC`.
- `thermal_publish.py` — publishes `bodyTemp`, `center`, `ambientSrc` (`sht45`/`mlx-internal`), `pipelineVerdict`, humidity/THI to MQTT. Thermal **alert rows are suppressed** at ingest by `thermal_guard.is_thermal_alert()` because raw frame centres masqueraded as pig temperatures (Master's 2026-11-02 ruling).
- `esp_watchdog.py` — measures MQTT silence (`mosquitto_sub -W window`) + AP association + DHCP lease; publishes `MIC_DISCONNECTED/RECOVERED` **only on state transition**; attaches a CCTV frame.
- **Research honesty:** super-resolution for temperature is **forbidden** — no peer-reviewed SR below 80×64, and RGB-guided SR injects false thermal edges. Bicubic display smoothing only (CANON §2.7).

### 4.2 Audio / classifier (`backend/cough/`)
- `audio_gate.py` — samples 2 s from `/esp/stream?rate=16000&raw=1`; checks nonzero %, RMS, DC, clip %, diff-mean; writes `/run/pigpulse/audio-ok`. Its systemd unit had `PrivateTmp=true` — **fixed** (commit `9158b22`), otherwise the classifier was gated forever.
- `cough_classifier.py` — PANNs CNN14 embeddings + logistic head, threshold 0.2061, 2 s windows, 1 alert/min. Saves WAV clips under `cough/clips/YYYYMMDD/`. Attaches CCTV frame to `COUGH` alerts (best-effort).
- `manual_session.py` + HTTP tests — manual-labelling path, added this session (commits `1df1fa6`, `0fad71d`).
- `/cough/api/status` → `ok:true, enabled:true, audio.connected:true`.

### 4.3 CCTV (`backend/cctv/`)
- `tapo_mjpeg_server.py` — loopback :8091 MJPEG, retried by the web server.
- `rtsp_recorder.py` / `storage_manager.py` / `tapo_clip_backup.py` — 900 s MP4 segments (204 MB on Pi at last check); camera SD card was retired after FAT failures, 87 clips archived.
- Camera management API blocked (needs cloud-owner password) — CANON §8.

### 4.4 Bridge / PocketBase (`backend/bridge/`, `deploy/pocketbase/`)
- `local_bridge.py` — MQTT→PB ingest; **suppresses thermal alert rows**; applies `apply_telemetry_guard()` to telemetry; `cloud_sync` marks rows `synced=false`.
- `thermal_guard.py` — strips `bodyTemp`, `verdict`, `alerts`, `temperature`, `status`; re-homes mic temperature→`ambient`.
- `json_lenient.py` — tolerant JSON parser (trailing-comma history).
- Schema: `telemetry`, `alerts`, `devices`, `pigs`, `audio_events` + `users`. Migrations in `deploy/pocketbase/bin/pb_migrations/`.
- **Stale:** `backend/setup/setup_pocketbase.py` creates the old 4-collection schema — do not use (CANON §2.3).

### 4.5 Portal / app server (`backend/portal/`, `systemd/`)
- `local_app.py` + `local_app.py` :80 portal — setup page `?setup=1`, read-only telemetry proxy `/api/telemetry?collection=...`, 403 on `/_/` admin.
- MAC-based resolver scripts (`pigpulse-ap-resolve`, `pigpulse-wlan-iface`) handle radio name swaps — proven 2026-11-21 13:08.
- `pigpulse-ap-watchdog.sh` — ghost-station deauth, degradation restart, power-save re-assert.

### 4.6 Mobile app (`frontend/mobile_app/`)
- Expo Router screens: `tabs/{index,live,history,events,roster,settings,edge-impulse}`, `thermal.tsx`, `setup.tsx`, `public-demo.tsx`, `web/analytics.tsx`.
- Hooks: `usePiThermal` (Tier 1 console + Tier 2 PB), `usePiCctv`, `usePocketbaseRealtime` (access-mode probing), `pcm-stream.ts` (Barn mic), `pi-thermal.ts` (data-URL JPEG frames to avoid grey boxes).
- **Verified on phone** (2026-11-21): Home showed "Sensors fresh", 2 devices, "Thermal view — Live — 42.7 °C".
- APK built by GitHub Actions (`build-apk.yml`) — **93 MB**, sent to Telegram as 34 MB 7z (msg 6544); plain upload failed the 50 MB bot limit. EAS free Android quota exhausted until 2026-12-01.

### 4.7 Landing page (`frontend/landing_page/`)
- Deployed to Vercel `pig-health-monitor`; `/` landing, `/app/` Expo web shell, `/api/telemetry` read-only JSON. Auto-deploy via `~/.local/bin/pigpulse-autodeploy.sh`. `scripts/deploy.sh` is **disabled** — do not re-enable.

### 4.8 Soak (`backend/scripts/soak_*`)
- `soak_collect.py` on the Pi writes `soak.db` (WAL) every 10 s — CPU temp/throttle, thermal/ambient state, ESP/MQTT health, PB rates, state changes. **Autonomous** — keeps recording with Wi-Fi/laptop/thermal down.
- Tools: `soak_report.py` (PNG+MD+HTML), `soak_live.py`, `soak_bench.py`.
- **WAL rule:** snapshot with SQLite backup API before copying; plain `scp` misses commits (CANON §2.8).

### 4.9 Firmware (`firmware/esp32s3-mic-ambient/`)
- Arduino/PlatformIO: `esp32s3_telemetry.ino` — I2S→TCP PCM, MQTT telemetry (boots/rssi/br/srf/sfw… counters), SHT45 with tolerant bus handling. Known-good `pigpulse-mic-sht45-20261113-shtfinal` (100 kHz, 50 ms timeout, bus reset after 6 fails) archived with sha256.
- **Uncommitted work in `src/main.cpp`/`platformio.ini`** (D0WD reference tree): MQTT packet-budget guard — `PubSubClient` buffer allocation check + `PigPulse::canPublishMqtt()` + truncation detection. This is a **real robustness fix, not stale** — preserve it.

### 4.10 Research / documentation
- `research-notes-fever-pipeline.md` — Jia et al. (2020) humidity/ambient rationale; open-air tropical caveat; peer-reviewed capability matrix in CANON §2.7.
- 76 Markdown files in `docs/`, 8 PDFs, 4 MP3s; `CANON.md` (94 KB) is authoritative; `PIGPULSE_DEPLOY_GUIDE.md` is the operator guide (committed `bd83886`).
- `docs/pig_health_monitor_setup_manual.md` is **stale Firebase-era** — do not use as a deployment reference.

---

## 5. HOMEOSTATIC (AUTONOMOUS) ASSESSMENT — devices deployed, no internet

| Capability | Works offline at the barn? | Evidence / note |
|---|---|---|
| AP `PigPulse` + DHCP + gateway | ✅ | hostapd/dnsmasq/static-IP are systemd; MAC-based resolver survives name swaps |
| Thermal capture + verdict | ✅ | local MLX→web_server; no cloud needed |
| Mic capture + classifier | ✅ | local TCP :9090 → gate → classifier; gate needs 2 s of valid audio |
| CCTV record + snapshot | ✅ | local RTSP→ffmpeg→:8091; **camera must be associated** |
| Alerts generation + storage | ✅ | watchdog + classifier publish to local MQTT→PB; watchdog runs even when clients are gone |
| Soak logging | ✅ | explicitly autonomous (CANON §2.8) |
| **Phone app live view** | ✅ **if on the barn AP** | local PB `192.168.69.1:8090` + console `:8080` |
| **Phone app remote / Funnel** | ❌ | no WAN at the barn; needs laptop tether or working WAN dongle |
| **Cloud sync to laptop PB** | ❌ | worker runs on the laptop; needs the barn reachable |
| Tailscale enrolment | ❌ | a node with no internet cannot contact the coordination server |
| OTA firmware update | ⚠️ | ArduinoOTA UDP 3232 works **on the barn LAN only** — must be physically near with a device on the AP |
| GitHub Actions APK build | ✅ | builds remotely; getting the APK to the phone requires physical transfer |

**Bottom line:** the rig is **homeostatic at the barn** — it will keep sensing, deciding, logging, and alerting indefinitely with no internet. What you lose while deployed is remote visibility and remote updates. That matches the design intent; nothing in the software needs to change for deployment.

---

## 6. LATEST VERIFIED LIVE STATE (2026-11-21 13:08 PST — NOT TODAY)

- **Services:** hostapd, dnsmasq, PocketBase, bridge, thermal, CCTV, RTSP recorder, portal, classifier, mosquitto, tailscaled — **all active**.
- **AP:** `PigPulse` on built-in radio (`wlan1` after swap), `192.168.69.1/24`, 3 stations (phone + ESP + POCO).
- **WAN dongle:** associated to GFiber, `192.168.254.127`.
- **Endpoints:** thermal `ok=True HYPERTHERMIA`; ambient `live 36 °C/61 %/THI 88.5`; mic `connected=True`; classifier `ok=True`; CCTV JPEG 51.8 KB (before the camera dropped).
- **Remote Funnel:** `/live/data`, `/live/ambient`, `/live/esp/status`, `/live/cough/api/status`, `/live/cctv?snapshot=1` — all 200.
- **Alerts DB:** 176 rows; 24 h: 14 MIC_DISCONNECTED + 14 MIC_RECOVERED (11 with frames), 3 COUGH (1 with frame).
- **Known gaps at that moment:** camera `.2` off the AP (CCTV 503); ESP supply reboots; WAN dongle flaky.

**Today (2026-11-22): UNVERIFIED — Pi offline.**

---

## 7. TESTS & REPO HEALTH (run today, local)

| Check | Result |
|---|---|
| `npm run test:backend` | **136 tests, OK** (31 s) |
| `npm run test:unit` (frontend) | **6 tests, OK** |
| `npm run ci:backend` | **backend OK** (bash -n + py_compile all files) |
| `npm run lint` | not run this session (would need node_modules install; CI runs it) |
| Git | branch `capstone-remediation-20261113`, tracking `github/…`, last commit `bd83886` pushed |
| Uncommitted | 7 modified + 3 untracked — all substantive (see §9), **preserve** |

---

## 8. STALE DATA — PROPOSAL ONLY (NOTHING DELETED)

Per the repo's data-loss rule and the agent safety rule, **no deletion was performed**. Here are the candidates, grouped by confidence. **Approve explicitly** if you want any removed.

### Tier A — safe build artifacts (regenerable, likely gitignored or untracked)
- `firmware/.../arduino/*/build/*.elf`, `*.map` (~80 MB total) — PlatformIO build outputs; regenerate with `pio run`.
- `legacy/firmware/.../.pio/build/esp32dev/firmware.{elf,map}` (~26 MB) — frozen legacy build outputs.
- `v3-mqtt-pocketbase/builds/PigPulse-v3-20260902-v2.apk` (109 MB) — superseded APK (generated, gitignored via `*.apk`).
- `enclosure/recovery-20261018/**/slicer/*.gcode` (~120 MB across revisions) — old slicer outputs; keep the `.blend`/source and the final revision only.

### Tier B — superseded but historically valuable (keep unless you want a lean repo)
- `docs/REPORT_LATEST.md` / `REPORT_PREVIOUS.md` — **currently modified** with Nov 16/17 data; these are automated daily reports, not code.
- `docs/*.mp3` (4 files, ~2.3 MB) — TTS summaries; regenerable.
- `docs/PIGPULSE_DAILY_BRIEFING_OCT272026.md` etc. — dated briefings, superseded by CANON but part of the research trail.
- `v3-mqtt-pocketbase/deploy/pocketbase/bin/pb_data.bak-20260929-prethermal/` — pre-thermal PB backup (~37 MB); keep as a rollback point until defense is done.
- `pkg`/enclosure `.blend1` autosaves — Blender backups; keep the final `.blend` if cleaning.

### Tier C — DO NOT DELETE
- `firmware/.../docs/known-good-*/` binaries + `KNOWN_GOOD.md` — required by hard rule R8 (archive before flashing).
- `deploy/pocketbase/bin/pb_migrations/` — schema history; PB replays it.
- `CANON.md`, `AUDIT_20261113_PI_STATE.md`, `research-notes-*`, `PIGPULSE_DEPLOY_GUIDE.md` — authoritative.
- The 7 uncommitted modified files — real fixes from prior sessions.

**Recommended safe cleanup (needs your yes):** Tier A only — removes ~300 MB of regenerable build outputs; zero source loss.

---

## 9. UNCOMMITTED WORK — PRESERVE AND COMMIT LATER

| File | What it is |
|---|---|
| `backend/thermal-pi/static/index.html` | Dashboard: don't render cached `nonzeroPct` as live when ESP offline/stale; show honest error text. **Real fix.** |
| `firmware/platformio.ini`, `firmware/src/main.cpp` (legacy D0WD tree) | MQTT packet-budget guard (buffer allocation + size check + truncation detection). **Real robustness fix.** |
| `frontend/.../app/+not-found.tsx`, `thermal.tsx` | Accessibility label formatting. Minor. |
| `docs/REPORT_LATEST.md`, `REPORT_PREVIOUS.md` | Dated daily report regeneration (Nov 16/17). |
| `docs/PROGRESS_UPDATE_20261122.md` (untracked) | Auto-generated weekly progress; reports "15 changed paths", "firmware tree missing" — it uses a shallow path heuristic, ignore its "missing" claims. |

I did **not** commit these — they may be another agent's or Master's in-progress work.

---

## 10. OUTSTANDING RISKS / NEXT STEPS (ranked)

1. **ESP power supply** — 15 POWERON reboots on 2026-11-21 → supply dropout. Physical fix when on site: **5 V ≥2 A, 18 AWG, 1000 µF bulk cap** at the ESP. This drives most MIC alerts and audio gaps.
2. **Camera association** — Tapo `.2` drops off the AP; CCTV 503 until it rejoins. Services auto-recover when it does.
3. **WAN dongle** — flaky; Pi may be offline again. Keep the laptop tether plan for remote access; do not rely on the dongle.
4. **Two SD cards unlabeled** (CANON §6 #14) — label them before the next Pi session.
5. **Cloud sync end-to-end** — CANON §6 #1 says built but historically unvalidated; later notes claim rows flowing. Re-verify with `python3 backend/workers/cloud_sync.py --once --dry-run` when back on the rig.
6. **AP firmware wedge recurrence** — CANON §0.2 has the exact recovery (reload brcmfmac + **re-run `pigpulse-ap-static-ip`**, otherwise the Barn gateway vanishes).
7. **Secrets** — camera RTSP still hardcoded (CANON §5); rotate if the repo is shared.

---

## 11. VERIFICATION COMMANDS (when you are back on site)

```bash
# Pi health
ssh pigpulse@192.168.69.1 'python3 ~/thermal-pi/scripts/pi_diag.py'
ssh pigpulse@192.168.69.1 'for s in hostapd dnsmasq pigpulse-pocketbase pigpulse-bridge pigpulse-thermal pigpulse-cctv pigpulse-cough mosquitto tailscaled; do printf "%-24s %s\n" $s $(systemctl is-active $s); done'
curl -sk https://192.168.69.1:8080/data | head -c 200
# AP invisible? -> CANON §0.2: reload brcmfmac, then /usr/local/sbin/pigpulse-ap-static-ip
# Local repo
npm run test:backend && npm run ci:backend && npm run test:unit
```

---

## 12. HONEST LIMITATIONS OF THIS AUDIT

- The Pi was **offline** — every Pi-side statement is from the **2026-11-21 13:08** readout, not today. No claim is made about the rig's current live state.
- `npm run lint` and the full CI workflow were not executed locally; CI is green by configuration, not re-run here.
- The 136 backend / 6 frontend tests passed on the **local** tree, which includes the uncommitted fixes — they are unaffected by the deployed Pi build.
- Nothing was deleted, nothing was committed, no firmware was flashed, no service was restarted. This was a read-only audit.
