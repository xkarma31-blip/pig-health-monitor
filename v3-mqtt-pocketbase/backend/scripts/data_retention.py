#!/usr/bin/env python3
"""
PigPulse v3 — Data Retention & Archival

Archives old telemetry and resolved alerts from PocketBase to CSV files,
then deletes the archived records to keep the database lean.

Usage:
    python3 data_retention.py                # dry run (default)
    python3 data_retention.py --apply        # actually archive and delete
    python3 data_retention.py --days 60      # override retention period

Retention policy:
    - telemetry: archive rows older than 30 days (configurable)
    - alerts: archive resolved alerts older than 90 days (configurable)
    - audio_events: archive rows older than 30 days

Output:
    archives/pigpulse-archive-YYYY-MM-DD/
        telemetry.csv
        alerts.csv
        audio_events.csv
        MANIFEST.json
"""

import argparse
import csv
import hashlib
import io
import json
import os
import sys
import time
import urllib.request
import urllib.error

# PocketBase on the laptop
PB_URL = os.environ.get("POCKETBASE_URL", "http://127.0.0.1:8090")
ARCHIVE_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "archives"
)

TELEMETRY_RETENTION_DAYS = 30
ALERT_RETENTION_DAYS = 90
AUDIO_RETENTION_DAYS = 30


def pb_list(collection, filter_str=None, page=1, per_page=500):
    """Fetch a page of records from PocketBase."""
    params = f"perPage={per_page}&page={page}&sort=-timestamp"
    if filter_str:
        params += f"&filter={urllib.request.quote(filter_str)}"
    url = f"{PB_URL}/api/collections/{collection}/records?{params}"
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def pb_delete(collection, record_id):
    """Delete a single record from PocketBase."""
    url = f"{PB_URL}/api/collections/{collection}/records/{record_id}"
    req = urllib.request.Request(url, method="DELETE")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def fetch_all(collection, filter_str, max_pages=100):
    """Paginate through all matching records."""
    all_records = []
    page = 1
    while page <= max_pages:
        result = pb_list(collection, filter_str, page=page, per_page=500)
        all_records.extend(result.get("items", []))
        if page >= result.get("totalPages", 0):
            break
        page += 1
    return all_records


def records_to_csv(records, columns):
    """Convert records to a CSV string."""
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for r in records:
        writer.writerow({c: r.get(c, "") for c in columns})
    return output.getvalue()


def sha256_str(content):
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def archive_collection(collection, filter_str, columns, archive_path, dry_run=True):
    """Fetch, write CSV, and optionally delete archived records."""
    print(f"\n── {collection} ──")
    print(f"  Filter: {filter_str}")

    records = fetch_all(collection, filter_str)
    print(f"  Found: {len(records)} records to archive")

    if not records:
        return {"collection": collection, "archived": 0, "deleted": 0}

    csv_content = records_to_csv(records, columns)
    csv_path = os.path.join(archive_path, f"{collection}.csv")

    if not dry_run:
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write(csv_content)
        print(f"  Written: {csv_path} ({len(csv_content)} bytes)")

        deleted = 0
        for r in records:
            rid = r.get("id")
            if rid:
                try:
                    pb_delete(collection, rid)
                    deleted += 1
                except urllib.error.HTTPError as e:
                    print(f"  Warning: failed to delete {rid}: {e.code}")
                except Exception as e:
                    print(f"  Warning: failed to delete {rid}: {e}")
            if deleted % 100 == 0 and deleted > 0:
                print(f"  Deleted {deleted}/{len(records)}...")
        print(f"  Deleted: {deleted} records from PocketBase")
    else:
        print(f"  [DRY RUN] Would write {len(csv_content)} bytes to {csv_path}")
        print(f"  [DRY RUN] Would delete {len(records)} records")
        deleted = 0

    return {
        "collection": collection,
        "archived": len(records),
        "deleted": deleted if not dry_run else 0,
        "sha256": sha256_str(csv_content),
        "bytes": len(csv_content),
    }


def main():
    parser = argparse.ArgumentParser(description="PigPulse data retention & archival")
    parser.add_argument(
        "--apply", action="store_true", help="Actually archive and delete (default: dry run)"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="Override telemetry/audio retention days (alerts use 3x this)",
    )
    parser.add_argument(
        "--pb-url", default=None, help="PocketBase URL override"
    )
    args = parser.parse_args()

    global PB_URL
    if args.pb_url:
        PB_URL = args.pb_url

    telem_days = args.days if args.days else TELEMETRY_RETENTION_DAYS
    alert_days = (args.days * 3) if args.days else ALERT_RETENTION_DAYS
    audio_days = args.days if args.days else AUDIO_RETENTION_DAYS

    dry_run = not args.apply
    now = int(time.time())
    date_str = time.strftime("%Y-%m-%d")

    print("═══════════════════════════════════════")
    print("  PigPulse — Data Retention & Archival  ")
    print("═══════════════════════════════════════")
    print(f"Mode: {'DRY RUN' if dry_run else 'APPLY (destructive)'}")
    print(f"PocketBase: {PB_URL}")
    print(f"Telemetry retention: {telem_days} days")
    print(f"Alert retention (resolved only): {alert_days} days")
    print(f"Audio retention: {audio_days} days")

    # Verify PocketBase is reachable
    try:
        pb_list("telemetry", per_page=1)
    except Exception as e:
        print(f"\nERROR: Cannot reach PocketBase at {PB_URL}: {e}")
        sys.exit(1)

    archive_path = os.path.join(ARCHIVE_DIR, f"pigpulse-archive-{date_str}")
    if not dry_run:
        os.makedirs(archive_path, exist_ok=True)

    telem_cutoff = now - telem_days * 86400
    alert_cutoff = now - alert_days * 86400
    audio_cutoff = now - audio_days * 86400

    manifest = {"date": date_str, "pocketbase": PB_URL, "dry_run": dry_run, "collections": []}

    # Telemetry
    result = archive_collection(
        "telemetry",
        f"timestamp<={telem_cutoff}",
        [
            "id", "deviceId", "timestamp", "hotspot", "center", "max", "min",
            "ambient", "humidity", "thi", "heatStressCon", "pipelineVerdict",
            "rms", "peak", "sr", "mic", "synced", "created",
        ],
        archive_path,
        dry_run,
    )
    manifest["collections"].append(result)

    # Resolved alerts only
    result = archive_collection(
        "alerts",
        f"timestamp<={alert_cutoff} && resolved=true",
        [
            "id", "deviceId", "type", "severity", "message", "timestamp",
            "resolved", "resolvedAt", "resolvedBy", "notes", "synced", "created",
        ],
        archive_path,
        dry_run,
    )
    manifest["collections"].append(result)

    # Audio events
    result = archive_collection(
        "audio_events",
        f"timestamp<={audio_cutoff}",
        ["id", "deviceId", "timestamp", "synced", "created"],
        archive_path,
        dry_run,
    )
    manifest["collections"].append(result)

    # Write manifest
    if not dry_run:
        manifest_path = os.path.join(archive_path, "MANIFEST.json")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        print(f"\nManifest: {manifest_path}")

    print("\n═══════════════════════════════════════")
    total = sum(c.get("archived", 0) for c in manifest["collections"])
    print(f"Total records {'to archive' if dry_run else 'archived'}: {total}")
    if dry_run:
        print("Run with --apply to execute.")
    print("═══════════════════════════════════════")


if __name__ == "__main__":
    main()
