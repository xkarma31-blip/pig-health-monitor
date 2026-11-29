# PigPulse Collaborative Links Audit — 2026-11-28 (L5 re-checked 2026-11-29)

**Date:** 2026-11-28 (original sweep) · **2026-11-29 (L5 re-check after the Drive cleanup)**  
**Scope:** Collaborative documents, repositories, hosted surfaces, and remote access links used by PigPulse.  
**Audit mode:** Read-only. No application source, account, deployment, or production service was changed.

## Summary

The supplied 2026-11-28 baseline was re-checked safely at **2026-11-28 18:40:14 +08:00**. The three Google collaboration exports, the OneDrive manuscript, the Google Drive folder, and both repository mirrors were reachable. The Vercel surfaces returned an account/usage gate rather than serving the app, the laptop funnel correctly required authentication, and the supplied Pi root URL still returned 404. The Pi baseline needs one important correction: the Pi is **not offline**—its `/live` route returned 200 with the page title `PigPulse — Barn Command Deck (Pi 4B)`, and the local Tailscale readout listed `pigpulse-pi` without an offline marker. Only the supplied root path is dead.

---

## Verdict summary

- **LIVE:** L1, L2, L3, L4, L6, L7. L4 is browser-only reachability.
- **DEAD (re-checked 2026-11-29):** L5. The shared Drive folder that backed this link was deleted during the approved archive cleanup; the link now returns HTTP 404. A verified local mirror exists — see finding 5.
- **BLOCKED:** L8. All checked Vercel variants returned HTTP 402.
- **AUTH-REQUIRED:** L9. The laptop funnel returned HTTP 401 as expected.
- **PATH-SPECIFIC:** L10. `/` is dead, but `/live` is live.
- **LOCAL-ONLY:** L11. All three repository documents are readable.

---

## Method

### Raw HTTP checks

Each external URL was checked with a read-only request that followed redirects, recorded the final URL, and retained the response body:

```bash
curl -sL --max-time 30 -o "$body_file" \
  -w '%{http_code} %{url_effective}\n' "$url"
wc -c < "$body_file"
```

The HTTP status, effective URL, byte count, response body, and curl exit status were recorded. A non-2xx response was classified from the **actual route response and its expected purpose**, not treated as generic downtime.

### Google document content checks

The edit pages were checked directly, and the content-bearing export endpoints were checked separately:

- **L1 CSV:** `https://docs.google.com/spreadsheets/d/1D2RJ_avG1Dneyzgk04l2utfCH4hh84lrdqCAdSN5esM/export?format=csv`
- **L2 TXT:** `https://docs.google.com/document/d/1gIoC2biR0HfDfn-PDwc7xcxRnLEFokpEpp2YSPoy-ug/export?format=txt`
- **L3 TSV:** `https://docs.google.com/spreadsheets/d/1dhQRgKIwlTv7lFyXgfo84VtOYLvDgXWa4heh-6D_-EM/export?format=tsv`

These export responses are the evidence that the documents returned content, rather than only a sign-in or landing page.

### OneDrive browser check

The raw OneDrive request could not establish document readability, so **L4 was also rendered in Chromium** using the Python Playwright sync API. The browser used headless mode, an isolated temporary profile, and `--no-sandbox`. The check recorded:

- Navigation HTTP status and final URL.
- Outer-page title.
- Presence of `iframe#WacFrame_Word_0`.
- Text blocks extracted from the rendered Word frame.

### Local and node-context checks

- L11 used `test -r` plus `stat -c` for existence, readability, size, and mode.
- The Pi node context was checked with `tailscale status`; this was supporting context, while HTTP supplied the link verdict.

---

## Collaborative-link audit table

| ID | Link name | Purpose | URL | Checked method | Observed status | Evidence | Verdict |
|---|---|---|---|---|---|---|---|
| **L1** | Gantt spreadsheet | Project schedule | <https://docs.google.com/spreadsheets/d/1D2RJ_avG1Dneyzgk04l2utfCH4hh84lrdqCAdSN5esM/edit> | Raw curl on edit page, then Google CSV export | Edit: **200**; CSV export: **200** | Export body: **1,458 bytes**; redirected to `doc-04-7c-sheets.googleusercontent.com`. Same byte count as baseline. | **LIVE** |
| **L2** | Checklist document | Deliverable checklist | <https://docs.google.com/document/d/1gIoC2biR0HfDfn-PDwc7xcxRnLEFokpEpp2YSPoy-ug/edit> | Raw curl on edit page, then Google TXT export | Edit: **200**; TXT export: **200** | Export body: **10,611 bytes**; redirected to `doc-0c-84-docstext.googleusercontent.com`. Same byte count as baseline. | **LIVE** |
| **L3** | Capstone spreadsheet | Capstone data | <https://docs.google.com/spreadsheets/d/1dhQRgKIwlTv7lFyXgfo84VtOYLvDgXWa4heh-6D_-EM/edit> | Raw curl on edit page, then Google TSV export | Edit: **200**; TSV export: **200** | Export body: **718 bytes**; redirected to `doc-08-a4-sheets.googleusercontent.com`. Same byte count as baseline. | **LIVE** |
| **L4** | OneDrive manuscript | Manuscript: *PigPulse: Sound and Fever with Raspberry Pi-Based Machine Learning for Open-Air Swine Farming* | <https://1drv.ms/w/c/9272348ac87b5645/IQCEtQsZDLghS7v1TAh9S8D2AWTQ6GaFFxaCBOuRiKOsEpw?e=mBIrJ7> | Raw curl, then Playwright/Chromium render of the Word frame | Raw: **200 auth page after redirect**; browser navigation: **200**, document frame rendered | Browser title: `PigPulseee.docx`; `iframe#WacFrame_Word_0` present; **37** unique blocks and **37,985** extracted characters. **Baseline difference:** raw curl previously returned 403; it now followed to `https://login.live.com/login.srf?...`. The browser result remains the decisive readability check. | **LIVE** — browser-only |
| **L5** | Google Drive offload folder | Archived/offloaded Pi data | <https://drive.google.com/open?id=11YpMfsJGpta0EMGh9dDmC7aAHbIlhMIA> | Raw curl with redirects, re-checked **2026-11-29** after the approved Drive cleanup | **404** (was **200** on 2026-11-28) | 2026-11-29 re-check: both `…/drive/folders/<id>?usp=drive_open` and `…/open?id=<id>` returned **HTTP 404**, 1,668-byte Drive error page (`Error 404 (Hindi Natagpuan)!!1`). Cause: the shared folder `pigpulse-offload/_staging_archive.zip/` was **deleted** during the 2026-11-29 archive cleanup. The original archive was nested under a directory named `_staging_archive.zip` because rclone treated a `.zip` upload as a directory. **Data is not lost** — a local MD5-verified mirror was taken before deletion; see finding 5. | **DEAD — restore + re-issue the share** |
| **L6** | GitHub repository | Source mirror | <https://github.com/xkarma31-blip/pig-health-monitor> | Raw curl with redirects | **200** | **265,121 bytes** of repository-page HTML. | **LIVE** |
| **L7** | Codeberg repository | Canonical upstream remote | <https://codeberg.org/Solrahk/pig-health-monitor> | Raw curl with redirects | **200** | **86,469 bytes** of repository-page HTML. | **LIVE** |
| **L8** | Vercel production surfaces | Hosted Expo web app | <https://pig-health-monitor.vercel.app/>; variants under `/app/` and `/app/tabs`; <https://pig-health-research-portfolio.vercel.app/>; legacy alias <https://mobileapp-lyart.vercel.app/> | Raw curl with redirects on every variant | **402** on all five checked URLs | Each response was **78 bytes** with body `Payment required` / `DEPLOYMENT_DISABLED`. **Baseline difference:** the response wording changed from `Your Team exceeded our fair use limits`; the precise Vercel account state was not read from the dashboard. | **BLOCKED** |
| **L9** | Tailscale funnel—laptop | Authenticated remote access | <https://solrahk-hp-laptop-15s-fq5xxx.tail2a25b0.ts.net/> | Raw curl with redirects | **401** | **25-byte** JSON body: `{"error": "unauthorized"}`. The host responded, so this is an access gate rather than an outage. | **AUTH-REQUIRED** |
| **L10** | Tailscale Pi hostname | Pi remote access | <https://pigpulse-pi.tail2a25b0.ts.net/> | Raw curl on `/`, then on `/live`; supporting `tailscale status` | `/`: **404**; `/live`: **200** | Root body: `{"code":404,"message":"Not Found.","data":{}}`. `/live`: **72,137 bytes**, title `PigPulse — Barn Command Deck (Pi 4B)`. `tailscale status` listed `pigpulse-pi` without an offline marker. **Baseline correction:** “Pi currently offline” is no longer supported. | **DEAD — root route only** |
| **L11** | Local source documents | Local concept, briefing, and decision sources | `docs/pig_health_monitor_concept_paper.md`; `docs/capstone_holistic_briefing.md`; `docs/archive/capstone_decision_matrix.md` | Local readability and `stat` checks | **3/3 readable** | Concept paper: **5,822 bytes**; holistic briefing: **5,202 bytes**; decision matrix: **3,249 bytes**. No public URL. | **LOCAL-ONLY** |

---

## `scripts/monitor.py` cross-reference

The source of truth is `/home/solrahk/pig-health-monitor/scripts/monitor.py`.

| `monitor.py` entry | Constant or path | Audit ID | Coverage result |
|---|---|---|---|
| `LINKS["gantt"]` | Google Sheets edit URL | **L1** | Present |
| `LINKS["checklist"]` | Google Docs edit URL | **L2** | Present |
| `LINKS["capstone"]` | Google Sheets edit URL | **L3** | Present |
| `LINKS["onedrive"]` | OneDrive share URL | **L4** | Present |
| `LOCAL_PATHS["concept"]` | `~/pig-health-monitor/docs/pig_health_monitor_concept_paper.md` | **L11** | Present |
| `LOCAL_PATHS["briefing"]` | `~/pig-health-monitor/docs/capstone_holistic_briefing.md` | **L11** | Present |
| `LOCAL_PATHS["matrix"]` | `~/pig-health-monitor/docs/archive/capstone_decision_matrix.md` | **L11** | Present |

Additional URL literals in the file are not extra collaborative-link entries:

- The three Google export URLs are content-fetch targets for L1–L3.
- `http://127.0.0.1:9222/json/version` is a local Chrome DevTools health probe.

**Missing monitored URLs:** none. Every external URL in `LINKS` and every local path in `LOCAL_PATHS` is represented above. L5–L10 remain in the audit scope but are not members of `LINKS`.

---

## Baseline differences

- **L4:** raw curl changed from HTTP 403 to an HTTP 200 Microsoft sign-in page after redirects. This does not weaken the browser verdict: the Word editor frame rendered and its text was extractable.
- **L5 (2026-11-29):** changed from HTTP 200 / 340,196 bytes to **HTTP 404**. This is a **deliberate consequence of the approved Drive cleanup**, not an outage — the shared folder was deleted after a verified local mirror was taken.
- **L8:** the HTTP 402 body changed from the supplied fair-use wording to `DEPLOYMENT_DISABLED`. The exact account/dashboard state remains unverified.
- **L10:** the baseline “Pi currently offline” claim is superseded by a reachable `/live` route and the current Tailscale node readout. The supplied root URL still returns 404.
- **L1, L2, L3, L6, L7, L9:** the supplied status/byte-count measurements were reproduced.

---

## Findings and recommended actions

1. **Use a browser for OneDrive checks.** Keep the Playwright render as the authoritative L4 check; a raw HTTP 200 on an authentication page is not proof that the manuscript is readable.
2. **Treat the Pi root as an invalid entry point.** Confirm the canonical Pi route in the project canon, then use `https://pigpulse-pi.tail2a25b0.ts.net/live` as the user-facing link if appropriate. The audit did not change any monitor constant.
3. **Do not misclassify Vercel 402.** The response proves the deployment was not served, but it does not by itself prove a billing cause, account suspension, or project state. Check the Vercel dashboard before assigning a precise cause.
4. **Re-check the proposed Pi replacement on the Pi itself.** The baseline named `/home/pigpulse/thermal-pi/app/` and `pigpulse-app-server.service` as the replacement. On this laptop, that path was absent and the user service was inactive/not present. The Pi was not queried, so the baseline replacement claim was not revalidated here.
5. **L5 is dead — restore the archive, then re-issue the share.** The Drive folder that backed the L5 share link was deleted on **2026-11-29** during the approved CCTV-archive cleanup, so the link now returns **HTTP 404** and **collaborators currently have no access**. The file itself was **not** thrown away: a local mirror was taken **first** and MD5-verified.
   - Mirror: `/home/solrahk/sandbox/pigpulse-offload-backup-20261129/_staging_archive.zip`
   - Size: **978,766,553 B** · MD5: `e5ee5370465560fdd7c32b03aafd81b8` (matches the Drive copy exactly)
   - Contents: 2,451 files / 1,187,178,631 B uncompressed — `soak/soak.db` (95,154,176 B), `cough/windows.jsonl` (3,763,096 B), `cough/clips/*.wav`, bench JSONs, and Nov-24 CCTV segments. **No credential-bearing filenames.**
   - Restore command:
     ```bash
     rclone copy /home/solrahk/sandbox/pigpulse-offload-backup-20261129/_staging_archive.zip \
       "gpdrive:PigPulse/cctv-pi-recs/pigpulse-offload/_staging_archive.zip/_staging_archive.zip"
     ```
     Expected MD5 after restore: `e5ee5370465560fdd7c32b03aafd81b8`.
   - After restoring, **re-issue the share** (the old folder id is gone). Until then treat L5 as **DEAD**, not as a monitoring gap.
   - Preserve the original quirk in operational notes: rclone uploads a `.zip` as a **directory**, so the object path ends in `_staging_archive.zip/_staging_archive.zip`.
6. **Know the monitor boundary.** `monitor.py` automates L1–L4 and L11. L5–L10 are audited links but are not currently in its `LINKS` mapping.

---

## Evidence sources

- Link source of truth: `/home/solrahk/pig-health-monitor/scripts/monitor.py`
- Local HTTP capture: `/tmp/opencode/link-audit-20261128/measurements.txt`
- OneDrive browser capture: `/tmp/opencode/link-audit-20261128/onedrive-playwright-result.json`
- Local-document sizes were read directly from the three files listed in L11.
- **L5 2026-11-29 re-check:** live curl captures at `/tmp/opencode/l5-now.body` and `/tmp/opencode/l5b.body` (both HTTP 404); local mirror + provenance + restore command in `/home/solrahk/sandbox/pigpulse-offload-backup-20261129/README.md`; archive evidence ledger in `/tmp/opencode/archive-evidence/`.
