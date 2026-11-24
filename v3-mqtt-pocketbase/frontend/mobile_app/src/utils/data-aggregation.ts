/**
 * PigPulse v3 — Client-side Data Aggregation
 *
 * Provides time-bucketed aggregation and summary statistics for telemetry
 * and alerts. Runs entirely client-side since PocketBase has no server-side
 * aggregation API.
 */

import { pbList } from './pocketbase';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type TimeBucket = {
  start: number;
  end: number;
  label: string;
  count: number;
  avgHotspot: number | null;
  avgCenter: number | null;
  avgAmbient: number | null;
  avgHumidity: number | null;
  maxHotspot: number | null;
  minAmbient: number | null;
  alertCount: number;
};

export type AlertSummary = {
  total: number;
  bySeverity: Record<string, number>;
  byType: Record<string, number>;
  resolved: number;
  unresolved: number;
  recentAlerts: Record<string, unknown>[];
};

export type FieldStats = { avg: number; min: number; max: number };

export type TelemetrySummary = {
  totalRows: number;
  dateRange: { from: string; to: string };
  hotspot: FieldStats | null;
  center: FieldStats | null;
  ambient: FieldStats | null;
  humidity: FieldStats | null;
  thi: FieldStats | null;
};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function safeNum(v: unknown): number | null {
  if (v == null) return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

/** Normalise epoch seconds or milliseconds to milliseconds. */
function toMs(v: unknown): number {
  const n = Number(v);
  if (!Number.isFinite(n) || n <= 0) return 0;
  return n > 1e12 ? n : n * 1000;
}

function computeStats(values: number[]): FieldStats | null {
  if (values.length === 0) return null;
  const avg = values.reduce((a, b) => a + b, 0) / values.length;
  return { avg, min: Math.min(...values), max: Math.max(...values) };
}

function bucketLabel(epochMs: number): string {
  const d = new Date(epochMs);
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

/** Build a PocketBase filter for records within the last N days. */
export function dateRangeFilter(daysBack: number): string {
  const cutoff = Math.floor(Date.now() / 1000) - daysBack * 86400;
  return `timestamp>=${cutoff}`;
}

// ---------------------------------------------------------------------------
// Paginated fetch (internal)
// ---------------------------------------------------------------------------

async function fetchPaged(
  collection: string,
  filter?: string,
  maxPages = 10,
  perPage = 500,
): Promise<Record<string, unknown>[]> {
  const all: Record<string, unknown>[] = [];
  let page = 1;
  while (page <= maxPages) {
    const result = await pbList(collection, {
      sort: '-timestamp',
      perPage,
      page,
      filter: filter || undefined,
    });
    all.push(...result.items);
    if (page >= result.totalPages) break;
    page++;
  }
  return all;
}

// ---------------------------------------------------------------------------
// Aggregation Functions
// ---------------------------------------------------------------------------

/** Aggregate telemetry into equal-width time buckets. */
export async function aggregateTelemetry(
  deviceId?: string,
  periodHours = 24,
  bucketCount = 24,
): Promise<TimeBucket[]> {
  const nowMs = Date.now();
  const startMs = nowMs - periodHours * 3600 * 1000;
  const cutoffSec = Math.floor(startMs / 1000);

  let filter = `timestamp>=${cutoffSec}`;
  if (deviceId) filter += ` && deviceId='${deviceId}'`;

  const records = await fetchPaged('telemetry', filter, 10, 500);

  const bucketWidth = (nowMs - startMs) / bucketCount;
  const buckets: TimeBucket[] = [];

  for (let i = 0; i < bucketCount; i++) {
    const bStart = startMs + i * bucketWidth;
    const bEnd = bStart + bucketWidth;
    buckets.push({
      start: bStart / 1000,
      end: bEnd / 1000,
      label: bucketLabel(bStart),
      count: 0,
      avgHotspot: null,
      avgCenter: null,
      avgAmbient: null,
      avgHumidity: null,
      maxHotspot: null,
      minAmbient: null,
      alertCount: 0,
    });
  }

  for (const r of records) {
    const ms = toMs(r.timestamp);
    if (ms < startMs || ms >= nowMs) continue;
    const idx = Math.min(Math.floor((ms - startMs) / bucketWidth), bucketCount - 1);
    const b = buckets[idx];
    b.count++;

    const hotspot = safeNum(r.hotspot);
    const center = safeNum(r.center);
    const ambient = safeNum(r.ambient);
    const humidity = safeNum(r.humidity);
    const alertBits = safeNum(r.alerts);

    if (hotspot !== null) {
      b.avgHotspot = b.avgHotspot === null ? hotspot : b.avgHotspot + hotspot;
      b.maxHotspot = b.maxHotspot === null ? hotspot : Math.max(b.maxHotspot, hotspot);
    }
    if (center !== null) {
      b.avgCenter = b.avgCenter === null ? center : b.avgCenter + center;
    }
    if (ambient !== null) {
      b.avgAmbient = b.avgAmbient === null ? ambient : b.avgAmbient + ambient;
      b.minAmbient = b.minAmbient === null ? ambient : Math.min(b.minAmbient, ambient);
    }
    if (humidity !== null) {
      b.avgHumidity = b.avgHumidity === null ? humidity : b.avgHumidity + humidity;
    }
    if (alertBits !== null && alertBits > 0) {
      b.alertCount++;
    }
  }

  // Convert sums to averages
  for (const b of buckets) {
    if (b.count > 0) {
      if (b.avgHotspot !== null) b.avgHotspot /= b.count;
      if (b.avgCenter !== null) b.avgCenter /= b.count;
      if (b.avgAmbient !== null) b.avgAmbient /= b.count;
      if (b.avgHumidity !== null) b.avgHumidity /= b.count;
    }
  }

  return buckets;
}

/** Get alert summary statistics for the last N days. */
export async function getAlertSummary(daysBack = 7): Promise<AlertSummary> {
  const filter = dateRangeFilter(daysBack);
  const records = await fetchPaged('alerts', filter, 50, 200);

  const bySeverity: Record<string, number> = {};
  const byType: Record<string, number> = {};
  let resolved = 0;
  let unresolved = 0;

  for (const r of records) {
    const sev = String(r.severity || 'UNKNOWN').toUpperCase();
    bySeverity[sev] = (bySeverity[sev] || 0) + 1;
    const typ = String(r.type || 'UNKNOWN').toUpperCase();
    byType[typ] = (byType[typ] || 0) + 1;
    if (r.resolved) resolved++;
    else unresolved++;
  }

  return {
    total: records.length,
    bySeverity,
    byType,
    resolved,
    unresolved,
    recentAlerts: records.slice(0, 10),
  };
}

/** Get telemetry summary statistics for a device over the last N days. */
export async function getTelemetrySummary(
  deviceId?: string,
  daysBack = 7,
): Promise<TelemetrySummary> {
  let filter = dateRangeFilter(daysBack);
  if (deviceId) filter += ` && deviceId='${deviceId}'`;

  const records = await fetchPaged('telemetry', filter, 10, 500);

  const hotspots: number[] = [];
  const centers: number[] = [];
  const ambients: number[] = [];
  const humidities: number[] = [];
  const this_: number[] = [];

  let earliest = Infinity;
  let latest = -Infinity;

  for (const r of records) {
    const ms = toMs(r.timestamp);
    if (ms > 0) {
      if (ms < earliest) earliest = ms;
      if (ms > latest) latest = ms;
    }
    const h = safeNum(r.hotspot);
    if (h !== null) hotspots.push(h);
    const c = safeNum(r.center);
    if (c !== null) centers.push(c);
    const a = safeNum(r.ambient);
    if (a !== null) ambients.push(a);
    const hu = safeNum(r.humidity);
    if (hu !== null) humidities.push(hu);
    const t = safeNum(r.thi);
    if (t !== null) this_.push(t);
  }

  return {
    totalRows: records.length,
    dateRange: {
      from: earliest < Infinity ? new Date(earliest).toISOString() : '',
      to: latest > -Infinity ? new Date(latest).toISOString() : '',
    },
    hotspot: computeStats(hotspots),
    center: computeStats(centers),
    ambient: computeStats(ambients),
    humidity: computeStats(humidities),
    thi: computeStats(this_),
  };
}
