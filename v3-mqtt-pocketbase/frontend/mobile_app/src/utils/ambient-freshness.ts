/**
 * Ambient (SHT45) freshness presentation helpers.
 *
 * The Pi console's `/ambient` payload (2026-12-18 freshness contract) carries
 * explicit labelled objects (`temperatureInfo`, `humidityInfo`, `thiInfo`) and
 * a top-level `freshness` block. Older consoles only sent flat keys + `state`.
 * This module normalises BOTH shapes so the app can render an honest badge
 * ("LIVE" / "STALE" / "RETAINED — LAST KNOWN" / "OFFLINE" / "NO DATA") and
 * never present a last-known value as current.
 *
 * Rules:
 *   - `live` is true ONLY when the reading is within the freshness window.
 *     A retained MQTT replay is never live.
 *   - The held value stays visible when stale/retained (so a farmer sees the
 *     last known number), but is labelled and dimmed by the caller.
 *   - A missing/older payload degrades to the legacy flat keys; nothing here
 *     throws on partial data.
 */
import type { PiAmbientData } from './pi-thermal';

export type AmbientTone = 'live' | 'stale' | 'retained' | 'offline' | 'nodata';

export interface AmbientFreshnessView {
  /** Held temperature (°C), or null when no reading exists. */
  temperature: number | null;
  /** Held relative humidity (%), or null when no reading exists. */
  humidity: number | null;
  /** True ONLY when the reading is live (never true for retained replay). */
  live: boolean;
  tone: AmbientTone;
  /** Short badge label, e.g. "LIVE", "STALE", "RETAINED — LAST KNOWN". */
  badge: string;
  /** Human age of the held reading, e.g. "12s ago" / "age unknown". */
  ageLabel: string;
  /** Provenance label: "MQTT", "MQTT retained (last known)", "no reading". */
  sourceLabel: string;
  state: string;
  stateReason: string | null;
  /** One-line summary: badge · age · source. */
  summary: string;
}

function finite(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

function firstFinite(...values: unknown[]): number | null {
  for (const v of values) {
    const n = finite(v);
    if (n !== null) return n;
  }
  return null;
}

export function formatAmbientAge(ageS: number | null | undefined): string {
  const s = finite(ageS);
  if (s === null) return 'age unknown';
  const secs = Math.max(0, Math.round(s));
  if (secs < 90) return `${secs}s ago`;
  if (secs < 5400) return `${Math.round(secs / 60)}m ago`;
  if (secs < 86400) return `${Math.round(secs / 3600)}h ago`;
  return `${(secs / 86400).toFixed(1)}d ago`;
}

export function ambientFreshnessView(amb: PiAmbientData): AmbientFreshnessView {
  const fresh = amb.freshness;
  const tinfo = amb.temperatureInfo;
  const hinfo = amb.humidityInfo;

  const state = String(fresh?.state ?? amb.state ?? 'unknown').toLowerCase();
  const rawSource = String(fresh?.source ?? tinfo?.source ?? '').toLowerCase();
  const isRetained = rawSource === 'retained';

  // Live only when the freshness contract says so (or a legacy console says
  // state === 'live'); a retained replay is NEVER live.
  const declaredLive =
    fresh !== undefined
      ? fresh.live === true
      : tinfo?.isLive === true || amb.isLive === true || state === 'live';
  const live = declaredLive && state === 'live' && !isRetained;

  // Prefer the labelled object (keeps last-known values when stale); fall back
  // to the legacy flat key for older consoles.
  const temperature = firstFinite(tinfo?.value, amb.temperature);
  const humidity = firstFinite(hinfo?.value, amb.humidity);

  const ageS = firstFinite(
    fresh?.ageS,
    tinfo?.ageS,
    amb.ambientAgeS,
    amb.ageS,
  );
  const ageLabel = formatAmbientAge(ageS);

  let tone: AmbientTone;
  let badge: string;
  if (live) {
    tone = 'live';
    badge = 'LIVE';
  } else if (isRetained) {
    tone = 'retained';
    badge = 'RETAINED — LAST KNOWN';
  } else if (state === 'stale') {
    tone = 'stale';
    badge = 'STALE';
  } else if (state === 'esp-offline' || state === 'mqtt-offline') {
    tone = 'offline';
    badge = state === 'esp-offline' ? 'ESP OFFLINE' : 'MQTT OFFLINE';
  } else if (state === 'sht-missing') {
    tone = 'nodata';
    badge = 'NO SENSOR DATA';
  } else if (state === 'no-data' || state === 'unknown') {
    tone = 'nodata';
    badge = 'NO DATA';
  } else if (state === 'live') {
    // A "live" state that failed the freshness guard (e.g. retained replay
    // mislabelled by an older console) must still not read as LIVE.
    tone = 'retained';
    badge = 'LAST KNOWN';
  } else {
    tone = 'stale';
    badge = state.toUpperCase();
  }

  const sourceLabel = isRetained
    ? 'MQTT retained (last known)'
    : rawSource === 'mqtt'
      ? 'MQTT'
      : rawSource === '' || rawSource === 'none'
        ? 'no reading'
        : rawSource;

  const parts = [badge, ageLabel];
  if (!isRetained && rawSource && rawSource !== 'none') parts.push(sourceLabel);
  const summary = parts.join(' · ');

  return {
    temperature,
    humidity,
    live,
    tone,
    badge,
    ageLabel,
    sourceLabel,
    state,
    stateReason: fresh?.stateReason ?? null,
    summary,
  };
}
