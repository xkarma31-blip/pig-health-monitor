/**
 * Environmental history panel (lane B3 contract, UI wiring).
 *
 * Real data only: rows come from the `telemetry` collection, are normalized
 * source-scoped by the B3 helpers, and are aggregated into buckets. A gap stays
 * a gap (mean null, never 0), unknown provenance is never promoted to valid,
 * and the numeric forecast stays unavailable because no evaluated model exists.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, ScrollView, Text, View, StyleSheet } from 'react-native';
import { useTheme, readableSecondary } from '../theme';
import { pbList } from '../utils/pocketbase';
import { cacheGet, cacheSet } from '../utils/storage-cache';
import {
  ENVIRONMENTAL_FIELDS,
  aggregateBuckets,
  assessEnvironmentalReadiness,
  detectTimestampUnit,
  forecastEnvironmental,
  historyBucketFilters,
  normalizeSeries,
  NO_MODEL_REASON,
  type BucketAggregate,
  type EnvironmentalField,
  type EnvironmentalSeries,
} from '../utils/environment-history';

const PERIODS = [
  { key: '24h', label: '24 h', ms: 24 * 60 * 60 * 1000 },
  { key: '7d', label: '7 days', ms: 7 * 24 * 60 * 60 * 1000 },
] as const;

// One read per bucket instead of one huge read: the proxy clamps perPage to
// 100, so the old `perPage: 5000, sort: 'timestamp'` read returned the OLDEST
// page (Sep 27..Nov 3) and left every bucket of the 24 h window a gap.
const HISTORY_BUCKETS = 24;
// 24 x 10 = 240 rows: above the 30-sample readiness floor, small enough to keep
// each response light and the proxy's 120 req / 60 s per-IP limit comfortable.
const ROWS_PER_BUCKET = 10;
const FETCH_BATCH = 6;

type PeriodKey = (typeof PERIODS)[number]['key'];
type LoadState = 'loading' | 'ready' | 'error';

function fmt(n: number | null, digits = 1): string {
  return n === null || !Number.isFinite(n) ? '—' : n.toFixed(digits);
}

function timeLabel(ms: number): string {
  return new Date(ms).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

const FIELD_LABEL: Record<EnvironmentalField, string> = {
  ambient: 'Ambient',
  humidity: 'Humidity',
};

export function EnvironmentalHistoryPanel() {
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;
  const [field, setField] = useState<EnvironmentalField>('ambient');
  const [period, setPeriod] = useState<PeriodKey>('24h');
  const [state, setState] = useState<LoadState>('loading');
  const [series, setSeries] = useState<EnvironmentalSeries | null>(null);
  const [buckets, setBuckets] = useState<BucketAggregate | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [reloadKey, setReloadKey] = useState(0);
  /** Live read failed; the shown values are the on-phone cache. */
  const [liveFailed, setLiveFailed] = useState(false);

  const spec = ENVIRONMENTAL_FIELDS[field];
  const sourceOptions = spec.sources;
  const [source, setSource] = useState<string>(sourceOptions[0]?.source ?? '');

  // The source in force is DERIVED, not synchronised: when the field changes
  // and the chosen source is not valid for it, fall back to that field's first
  // source. Deriving avoids a setState inside an effect (and a render pass
  // that would briefly show the wrong source's data).
  const activeSource = sourceOptions.some((s) => s.source === source)
    ? source
    : (sourceOptions[0]?.source ?? '');

  /**
   * Fetch and compute. PURE: it returns the computed series/buckets and never
   * calls setState, so the effect can apply the result in a callback without a
   * cascading render.
   */
  const load = useCallback(async (onCached?: (c: { normalized: EnvironmentalSeries; aggregated: BucketAggregate; at: number }) => void) => {
    const end = Date.now();
    const start = end - (PERIODS.find((p) => p.key === period)?.ms ?? PERIODS[0].ms);

    const compute = (rows: Record<string, unknown>[]) => {
      const detected = detectTimestampUnit(rows[0]?.timestamp);
      const unit = detected === 'seconds' ? 'seconds' : 'milliseconds';
      const normalized = normalizeSeries(rows, {
        field,
        source: activeSource,
        unit,
        now: end,
        // The (field, source) pair is a declared instrument in
        // ENVIRONMENTAL_FIELDS and the SHT45 zero-default rows (ambient=0 and
        // humidity=0 when the probe is not ready) are excluded by the bucket
        // filter. Without 'declared' every in-range number stays 'unknown' and
        // the chart is empty by construction — the old screen reported
        // "valid coverage 0.00" even when rows were present.
        measurementProvenance: 'declared',
      });
      const aggregated = aggregateBuckets(normalized.samples, {
        start,
        end,
        buckets: HISTORY_BUCKETS,
        field,
        source: activeSource,
      });
      return { normalized, aggregated, at: end };
    };

    // Show the on-phone cache immediately, then replace it with live data.
    // Cache key is scoped to (source, field, period): the unscoped key served
    // the old source's rows after switching chips.
    const cacheKey = `telemetry-history:${activeSource}:${field}:${period}`;
    const hit = await cacheGet<Record<string, unknown>[]>(cacheKey);
    const cached = hit && Array.isArray(hit.v) ? compute(hit.v) : null;
    // Paint the cache before the network round-trip, so offline opens show the
    // last known series immediately (clearly marked as cached below).
    if (cached && onCached) onCached(cached);
    try {
      const filters = historyBucketFilters(activeSource, field, start, end, HISTORY_BUCKETS);
      const items: Record<string, unknown>[] = [];
      for (let i = 0; i < filters.length; i += FETCH_BATCH) {
        const batch = filters.slice(i, i + FETCH_BATCH);
        const pages = await Promise.all(
          batch.map((filter) =>
            pbList<Record<string, unknown>>('telemetry', {
              filter,
              sort: 'timestamp',
              perPage: ROWS_PER_BUCKET,
              fields: 'deviceId,timestamp,ambient,humidity',
            }).then((r) => r.items),
          ),
        );
        for (const page of pages) items.push(...page);
      }
      void cacheSet(cacheKey, items);
      return { live: compute(items), cached };
    } catch {
      return { live: null, cached };
    }
  }, [field, period, activeSource]);

  useEffect(() => {
    let cancelled = false;
    // The result is applied in a callback, so no setState runs synchronously
    // in the effect body.
    void load((cached) => {
      if (cancelled) return;
      setSeries(cached.normalized);
      setBuckets(cached.aggregated);
      setNow(cached.at);
      setState('ready');
    }).then((r) => {
      if (cancelled || !r) return;
      if (r.live) {
        setSeries(r.live.normalized);
        setBuckets(r.live.aggregated);
        setNow(r.live.at);
        setState('ready');
        setLiveFailed(false);
      } else if (r.cached) {
        // Cached rows stay usable, but never pass for live data.
        setLiveFailed(true);
      } else {
        setState('error');
      }
    });
    return () => { cancelled = true; };
  }, [load, reloadKey]);

  const readiness = useMemo(() => {
    if (!series) return null;
    const newest = series.coverage.lastMs ?? null;
    return assessEnvironmentalReadiness({
      sourceSupported: true,
      rowCount: series.coverage.rows,
      validCount: series.coverage.valid,
      requiredCoverage: 0.9,
      minValidSamples: 30,
      inputAgeMs: newest === null ? null : now - newest,
      maxInputAgeMs: 10 * 60 * 1000,
      horizonMinutes: 30,
    });
  }, [series, now]);

  const forecast = useMemo(() => {
    if (!series) return null;
    return forecastEnvironmental({
      capability: {
        sourceSupported: true,
        rowCount: series.coverage.rows,
        validCount: series.coverage.valid,
        requiredCoverage: 0.9,
        minValidSamples: 30,
        inputAgeMs: null,
        maxInputAgeMs: 10 * 60 * 1000,
        horizonMinutes: 30,
      },
      target: field,
      history: series.samples,
      cutoffMs: now,
      predictor: undefined,
    });
  }, [series, field, now]);

  const chip = (label: string, active: boolean, onPress: () => void, key: string) => (
    <Text
      key={key}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: active }}
      style={[
        styles.chip,
        {
          backgroundColor: active ? colors.accentSoft : colors.surface,
          borderColor: active ? colors.accent : colors.divider,
          borderRadius: radius.sm,
        },
      ]}
    >
      <Text style={[typography.bodySmall, { color: active ? colors.accent : colors.textSecondary, fontSize: 16, fontWeight: '600' }]}>
        {label}
      </Text>
    </Text>
  );

  return (
    <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: spacing.lg, paddingBottom: spacing.xxl + 72 }}>
      <Text style={[typography.h2, { color: colors.textPrimary, marginBottom: spacing.xs }]}>Environmental trends</Text>
      <Text style={[typography.bodySmall, { color: colors.textSecondary, marginBottom: spacing.md, fontSize: 16 }]}>
        Stored {FIELD_LABEL[field].toLowerCase()} readings from the selected source. Gaps stay gaps — nothing is imputed.
      </Text>

      <View style={styles.row}>
        {sourceOptions.map((s) =>
          chip(s.source, s.source === activeSource, () => {
            setState('loading');
            setSource(s.source);
          }, `src-${s.source}`),
        )}
      </View>
      <View style={[styles.row, { marginTop: spacing.xs }]}>
        {chip('Ambient', field === 'ambient', () => {
          setState('loading');
          setField('ambient');
        }, 'f-ambient')}
        {chip('Humidity', field === 'humidity', () => {
          setState('loading');
          setField('humidity');
        }, 'f-humidity')}
      </View>
      <View style={[styles.row, { marginTop: spacing.xs }]}>
        {PERIODS.map((p) =>
          chip(p.label, p.key === period, () => {
            setState('loading');
            setPeriod(p.key);
          }, `p-${p.key}`),
        )}
      </View>

      {liveFailed && state === 'ready' ? (
        <View
          accessibilityRole="alert"
          style={[styles.cachedNotice, { backgroundColor: colors.watchSoft, borderRadius: radius.md, marginTop: spacing.md }]}
        >
          <Text style={[typography.bodySmall, { color: colors.textPrimary, flex: 1, fontSize: 16 }]}>
            Live read failed — showing cached readings from {timeLabel(now)}.
          </Text>
          <Text
            onPress={() => setReloadKey((k) => k + 1)}
            accessibilityRole="button"
            accessibilityLabel="Retry loading environmental history"
            style={[typography.body, { color: colors.textPrimary, fontSize: 16, fontWeight: '700', paddingHorizontal: 16, paddingVertical: 12 }]}
          >
            Retry
          </Text>
        </View>
      ) : null}

      {state === 'loading' ? (
        <View style={{ marginTop: spacing.lg }}>
          <ActivityIndicator color={colors.accent} />
        </View>
      ) : state === 'error' ? (
        <View style={{ marginTop: spacing.lg, alignItems: 'flex-start' }}>
          <Text style={[typography.body, { color: colors.alert, fontSize: 16 }]}>
            Couldn't load environmental history. Check the connection and try again.
          </Text>
          <Text
            onPress={() => setReloadKey((k) => k + 1)}
            accessibilityRole="button"
            accessibilityLabel="Retry loading environmental history"
            style={[typography.body, { color: colors.accent, fontSize: 16, fontWeight: '700', marginTop: spacing.md, paddingVertical: 12, minHeight: 44 }]}
          >
            Retry
          </Text>
        </View>
      ) : (
        <>
          <View style={[styles.card, { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.md, marginTop: spacing.md }]}>
            <Text style={[typography.h2, { color: colors.textPrimary, marginBottom: spacing.xs }]}>Readiness</Text>
            <Text style={[typography.bodySmall, { color: colors.textSecondary, fontSize: 16 }]}>
              {readiness ? readiness.status.replace(/-/g, ' ') : '—'}
              {readiness && 'reason' in readiness ? ` — ${readiness.reason}` : ''}
            </Text>
            <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: spacing.xs, fontSize: 16 }]}>
              {series ? `${series.coverage.valid} valid of ${series.coverage.accepted} accepted (${series.coverage.rows} rows)` : '—'}
            </Text>
          </View>

          <View style={[styles.card, { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.md, marginTop: spacing.md }]}>
            <Text style={[typography.h2, { color: colors.textPrimary, marginBottom: spacing.xs }]}>Trend</Text>
            {buckets && buckets.buckets.length > 0 ? (
              buckets.buckets.map((b) => (
                <View key={b.start} style={styles.bucketRow}>
                  <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16 }]}>{timeLabel(b.start)}</Text>
                  <Text style={[typography.bodySmall, { color: b.mean === null ? readableSecondary(theme) : colors.textPrimary, fontSize: 16 }]}>
                    {b.mean === null ? 'gap' : `${fmt(b.mean)} ${spec.unit}`}
                  </Text>
                </View>
              ))
            ) : (
              <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16 }]}>No samples in this window.</Text>
            )}
          </View>

          <View style={[styles.card, { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.md, marginTop: spacing.md }]}>
            <Text style={[typography.h2, { color: colors.textPrimary, marginBottom: spacing.xs }]}>Prediction</Text>
            <Text style={[typography.bodySmall, { color: colors.textSecondary, fontSize: 16 }]}>
              {forecast && !forecast.available ? NO_MODEL_REASON : 'Unavailable in this build.'}
            </Text>
          </View>
        </>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { paddingHorizontal: 14, paddingVertical: 10, borderWidth: 1, minHeight: 44, justifyContent: 'center' },
  card: { padding: 16, borderWidth: StyleSheet.hairlineWidth },
  bucketRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 6 },
  cachedNotice: { flexDirection: 'row', alignItems: 'center', paddingLeft: 12 },
});