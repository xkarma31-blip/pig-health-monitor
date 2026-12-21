/**
 * PigPulse v3 — Data Export Utilities
 *
 * CSV export, text summary reports, and cross-platform sharing for alerts
 * and telemetry data. Zero external dependencies.
 */

import { Platform, Share } from 'react-native';
import { pbList } from './pocketbase';
import { csvCell } from './csv';

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Normalise an epoch value (seconds or milliseconds) to an ISO string. */
function formatEpoch(value: unknown): string {
  if (value == null) return '';
  const n = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(n) || n <= 0) return '';
  const ms = n > 1e12 ? n : n * 1000;
  try {
    return new Date(ms).toISOString();
  } catch {
    return '';
  }
}

/** Convert an array of records to a CSV string with the given column order. */
function recordsToCsv(
  records: Record<string, unknown>[],
  columns: string[],
  formatters?: Record<string, (v: unknown) => string>,
): string {
  const header = columns.map(csvCell).join(',');
  const rows = records.map((r) =>
    columns
      .map((col) => {
        const raw = r[col];
        const fmt = formatters?.[col];
        return csvCell(fmt ? fmt(raw) : raw);
      })
      .join(','),
  );
  return [header, ...rows].join('\n');
}

// ---------------------------------------------------------------------------
// Paginated fetchers
// ---------------------------------------------------------------------------

/** Fetch ALL alerts from PocketBase, paginating through all pages. */
export async function fetchAllAlerts(filter?: string): Promise<Record<string, unknown>[]> {
  const all: Record<string, unknown>[] = [];
  const perPage = 200;
  let page = 1;
  const maxPages = 50;
  while (page <= maxPages) {
    const result = await pbList('alerts', {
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

/**
 * Fetch telemetry, capped at 5000 rows (50 pages × 100). 100 is the public
 * proxy's per-page clamp, so the same page count means the same cap on web and
 * native. Callers disclose that the export is bounded.
 */
export async function fetchAllTelemetry(filter?: string): Promise<Record<string, unknown>[]> {
  const all: Record<string, unknown>[] = [];
  const perPage = 100;
  let page = 1;
  const maxPages = 50;
  while (page <= maxPages) {
    const result = await pbList('telemetry', {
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
// CSV Exports
// ---------------------------------------------------------------------------

const ALERT_COLUMNS = [
  'id',
  'deviceId',
  'type',
  'severity',
  'message',
  'timestamp',
  'resolved',
  'resolvedAt',
  'resolvedBy',
  'notes',
  'created',
];

const TELEMETRY_COLUMNS = [
  'id',
  'deviceId',
  'timestamp',
  'hotspot',
  'center',
  'max',
  'min',
  'ambient',
  'humidity',
  'thi',
  'heatStressCon',
  'pipelineVerdict',
  'created',
];

const epochFormatters: Record<string, (v: unknown) => string> = {
  timestamp: formatEpoch,
  resolvedAt: formatEpoch,
};

/** Export alerts as a CSV string. */
export async function exportAlertsCsv(filter?: string): Promise<string> {
  const records = await fetchAllAlerts(filter);
  return recordsToCsv(records, ALERT_COLUMNS, epochFormatters);
}

/** Export telemetry as a CSV string. */
export async function exportTelemetryCsv(filter?: string): Promise<string> {
  const records = await fetchAllTelemetry(filter);
  return recordsToCsv(records, TELEMETRY_COLUMNS, epochFormatters);
}

// ---------------------------------------------------------------------------
// Summary Report
// ---------------------------------------------------------------------------

function safeNum(v: unknown): number | null {
  if (v == null) return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

function statLine(label: string, values: number[]): string {
  if (values.length === 0) return `  ${label}: no data`;
  const avg = values.reduce((a, b) => a + b, 0) / values.length;
  const min = Math.min(...values);
  const max = Math.max(...values);
  return `  ${label}: avg ${avg.toFixed(1)}  min ${min.toFixed(1)}  max ${max.toFixed(1)}`;
}

/** Generate a human-readable text summary report. */
export async function generateSummaryReport(): Promise<string> {
  const now = Date.now() / 1000;
  const sevenDaysAgo = now - 7 * 86400;
  const filter = `timestamp>=${sevenDaysAgo}`;

  const [alerts, telemetry] = await Promise.all([
    fetchAllAlerts(filter),
    fetchAllTelemetry(filter),
  ]);

  const severityCounts: Record<string, number> = {};
  const typeCounts: Record<string, number> = {};
  let resolved = 0;
  let unresolved = 0;

  for (const a of alerts) {
    const sev = String(a.severity || 'UNKNOWN').toUpperCase();
    severityCounts[sev] = (severityCounts[sev] || 0) + 1;
    const typ = String(a.type || 'UNKNOWN').toUpperCase();
    typeCounts[typ] = (typeCounts[typ] || 0) + 1;
    if (a.resolved) resolved++;
    else unresolved++;
  }

  const hotspots: number[] = [];
  const centers: number[] = [];
  const ambients: number[] = [];
  const humidities: number[] = [];

  for (const t of telemetry) {
    const h = safeNum(t.hotspot);
    if (h !== null) hotspots.push(h);
    const c = safeNum(t.center);
    if (c !== null) centers.push(c);
    const a = safeNum(t.ambient);
    if (a !== null) ambients.push(a);
    const hu = safeNum(t.humidity);
    if (hu !== null) humidities.push(hu);
  }

  const lines = [
    '═══════════════════════════════════════',
    '       PigPulse — Weekly Summary       ',
    '═══════════════════════════════════════',
    '',
    `Generated: ${new Date().toLocaleString()}`,
    `Period: last 7 days`,
    '',
    '── ALERTS ─────────────────────────────',
    `Total: ${alerts.length}`,
    `Resolved: ${resolved}  |  Unresolved: ${unresolved}`,
    '',
    'By severity:',
    ...Object.entries(severityCounts).map(([k, v]) => `  ${k}: ${v}`),
    '',
    'By type:',
    ...Object.entries(typeCounts).map(([k, v]) => `  ${k}: ${v}`),
    '',
    '── TELEMETRY ──────────────────────────',
    `Total readings: ${telemetry.length}`,
    '',
    statLine('Hotspot (°C)', hotspots),
    statLine('Center (°C)', centers),
    statLine('Ambient (°C)', ambients),
    statLine('Humidity (%)', humidities),
    '',
    '═══════════════════════════════════════',
  ];

  return lines.join('\n');
}

// ---------------------------------------------------------------------------
// Share / Download
// ---------------------------------------------------------------------------

/** Trigger a file download in a web browser. */
function triggerWebDownload(content: string, filename: string, mimeType: string): void {
  if (typeof document === 'undefined') return;
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  // Revoking synchronously can cancel the download in some browsers.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Share a text/CSV payload via the platform share sheet, clipboard, or download. */
export async function shareData(
  title: string,
  content: string,
  filename?: string,
): Promise<void> {
  if (Platform.OS === 'web') {
    // Web: try navigator.share → clipboard → download fallback
    if (typeof navigator !== 'undefined' && navigator.share) {
      try {
        await navigator.share({ title, text: content });
        return;
      } catch {
        /* user cancelled or unsupported */
      }
    }
    if (typeof navigator !== 'undefined' && navigator.clipboard) {
      try {
        await navigator.clipboard.writeText(content);
        return;
      } catch {
        /* clipboard blocked */
      }
    }
    const fallbackName = filename || `${title}.txt`;
    const mime = fallbackName.toLowerCase().endsWith('.csv') ? 'text/csv;charset=utf-8' : 'text/plain;charset=utf-8';
    triggerWebDownload(content, fallbackName, mime);
  } else {
    // Native: OS share sheet
    await Share.share({ title, message: content });
  }
}
