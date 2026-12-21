import React, { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  FlatList,
  Image,
  Platform,
  Pressable,
  ScrollView,
  Text,
  TextInput,
  View,
  StyleSheet,
} from 'react-native';
import { useTheme, statusColor, elevation, readableSecondary, readableStatus, type Status } from '../../theme';
import { pbList } from '../../utils/pocketbase';
import { subscribeAlerts } from '../../utils/pocketbase-data';
import { pbUpdate } from '../../utils/pocketbase-update';
import { cacheGet, cacheSet } from '../../utils/storage-cache';
import { ensureNotificationPermission, notifyAlert } from '../../utils/notifications';
import { telemetryTime } from '../../utils/telemetry-time';
import { useBreakpoint } from '../../hooks/useBreakpoint';
import { useAuth } from '../../hooks/useAuth';
import { mapAlert, typeDisplay, type AlertItem, type AlertKind } from '../../utils/alert-record';
import { AlertDetail } from '../../components/AlertDetail';
import { CCTV_ENABLED } from '../../utils/feature-flags';
import { exportAlertsCsv, generateSummaryReport, shareData } from '../../utils/data-export';
import {
  ActionButton,
  AlertIcon,
  Badge,
  CheckIcon,
  EmptyState,
  InfoIcon,
  ListGroup,
  SearchIcon,
  Skeleton,
  ThermometerIcon,
  WaveformIcon,
  FocusFade,
} from '../../components/primitives';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

type EventItem = AlertItem & {
  timestamp: string;
  raw: Record<string, unknown>;
  resolved: boolean;
};

type LoadState = 'loading' | 'ready' | 'error';

/** Visual severity: only CRITICAL/SEVERE tokens get the full "really dangerous" treatment. */
type Tier = 'critical' | 'alert' | 'watch' | 'info';
function tierOf(item: { status: AlertItem['status']; severityToken: string; resolved: boolean }): Tier {
  const token = item.severityToken.toUpperCase();
  if (token === 'CRITICAL' || token === 'SEVERE') return 'critical';
  if (item.status === 'alert') return 'alert';
  if (item.status === 'watch') return 'watch';
  return 'info';
}

type SeverityFilter = 'all' | 'CRITICAL' | 'WARNING' | 'INFO';
type KindFilter = 'all' | 'thermal' | 'sound' | 'system';
type StatusFilter = 'all' | 'active' | 'resolved';
type DateFilter = 'all' | 'today' | '7d' | '30d';

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function formatTimestamp(value: unknown): string {
  const ts = telemetryTime(value);
  if (!Number.isFinite(ts)) return '';
  return new Date(ts).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

function toEvent(id: string, record: Record<string, unknown>): EventItem {
  return {
    ...mapAlert(id, record),
    timestamp: formatTimestamp(record.timestamp ?? record.ts ?? record.createdAt),
    raw: record,
    resolved: Boolean(record.resolved),
  };
}

function kindGlyph(kind: AlertKind, color: string) {
  switch (kind) {
    case 'sound':
      return <WaveformIcon size={13} color={color} />;
    case 'system':
      return <AlertIcon size={13} color={color} />;
    case 'unknown':
      return <InfoIcon size={13} color={color} />;
    default:
      return <ThermometerIcon size={11} color={color} />;
  }
}

function dateFilterToEpoch(df: DateFilter): number {
  if (df === 'all') return 0;
  const now = Date.now() / 1000;
  if (df === 'today') return now - 86400;
  if (df === '7d') return now - 7 * 86400;
  return now - 30 * 86400;
}

// ---------------------------------------------------------------------------
// Filter chip component
// ---------------------------------------------------------------------------

function FilterChip({
  label,
  active,
  onPress,
  colors,
  spacing,
  radius,
  typography,
}: {
  label: string;
  active: boolean;
  onPress: () => void;
  colors: ReturnType<typeof useTheme>['colors'];
  spacing: ReturnType<typeof useTheme>['spacing'];
  radius: ReturnType<typeof useTheme>['radius'];
  typography: ReturnType<typeof useTheme>['typography'];
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`Filter: ${label}`}
      accessibilityState={{ selected: active }}
      style={[
        styles.chip,
        {
          backgroundColor: active ? colors.accent : colors.surfaceAlt,
          borderRadius: radius.pill,
          paddingHorizontal: spacing.md,
          paddingVertical: 8,
          marginRight: spacing.xs,
          marginBottom: spacing.xs,
          minHeight: 44,
          justifyContent: 'center',
        },
      ]}
    >
      <Text
        style={[
          typography.body,
          {
            color: active ? colors.onAccent : colors.textSecondary,
            fontSize: 16,
            fontWeight: active ? '700' : '400',
          },
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

// ---------------------------------------------------------------------------
// Main Screen
// ---------------------------------------------------------------------------

type AlertCardProps = {
  item: EventItem;
  resolving: boolean;
  /** False on the read-only web build (no write path exists there). */
  canResolve: boolean;
  onOpen: (raw: Record<string, unknown>) => void;
  onResolve: (id: string) => void | Promise<void>;
};

/** One alert. Memoized: a keystroke in the search box redraws only the cards whose content changed. */
const AlertCard = memo(function AlertCard({ item, resolving, canResolve, onOpen, onResolve }: AlertCardProps) {
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;
  const glyphColor = (status: Status) => statusColor(colors, status).fg;
  const tier = tierOf(item);
  const live = !item.resolved;
  const badgeStatus: Status = tier === 'critical' ? 'critical' : item.status;
  const tone = live && tier !== 'info' ? statusColor(colors, tier === 'critical' ? 'critical' : tier === 'alert' ? 'alert' : 'watch') : null;
  return (
    <Pressable
      onPress={() => onOpen(item.raw)}
      accessibilityRole="button"
      accessibilityLabel={`Alert: ${item.message}`}
      accessibilityHint={
        CCTV_ENABLED
          ? 'Opens what happened, with the camera capture frame'
          : 'Opens what happened'
      }
    >
      <View
        style={[
          styles.eventCard,
          {
            backgroundColor: live && tier === 'critical' ? colors.criticalSoft : colors.surface,
            borderRadius: radius.lg,
            borderCurve: 'continuous',
            padding: spacing.lg,
            paddingLeft: tone ? spacing.lg + 6 : spacing.lg,
            marginBottom: spacing.md,
            opacity: item.resolved ? 0.78 : 1,
            ...elevation(theme, 1),
            ...(live && tier === 'critical' ? { borderWidth: 1.5, borderColor: colors.critical } : null),
          },
        ]}
      >
        {tone ? (
          <View
            pointerEvents="none"
            style={{
              position: 'absolute',
              left: spacing.md - 2,
              top: spacing.lg,
              bottom: spacing.lg,
              width: 4,
              borderRadius: 2,
              backgroundColor: tone.fg,
            }}
          />
        ) : null}
        <View style={styles.eventTop}>
          <View style={{ flexDirection: 'row', alignItems: 'center', flex: 1 }}>
            <Badge
              label={item.label}
              status={badgeStatus}
              icon={kindGlyph(item.kind, glyphColor(badgeStatus))}
            />
            {item.resolved ? (
              <View
                style={[
                  styles.resolvedBadge,
                  {
                    backgroundColor: colors.accentSoft,
                    borderRadius: radius.pill,
                    marginLeft: spacing.xs,
                  },
                ]}
              >
                <CheckIcon size={10} color={colors.healthy} />
                <Text
                  style={{
                    color: colors.healthy,
                    fontSize: 12,
                    fontWeight: '700',
                    marginLeft: 3,
                  }}
                >
                  Resolved
                </Text>
              </View>
            ) : null}
          </View>
          {item.timestamp ? (
            <Text
              style={[
                typography.bodySmall,
                { color: readableSecondary(theme), fontSize: 16, marginLeft: spacing.xs },
              ]}
            >
              {item.timestamp}
            </Text>
          ) : null}
        </View>
        <Text
          style={[
            typography.body,
            {
              color: item.resolved ? colors.textSecondary : colors.textPrimary,
              marginTop: spacing.sm,
              fontSize: 16,
              lineHeight: 23,
            },
          ]}
        >
          {item.message}
        </Text>
        <Text
          style={[
            typography.bodySmall,
            { color: readableSecondary(theme), marginTop: 6, fontSize: 16 },
          ]}
        >
          {typeDisplay(item)}
        </Text>
        {CCTV_ENABLED && item.frame ? (
          <Image
            source={{ uri: item.frame }}
            style={[
              styles.frame,
              { marginTop: spacing.sm, backgroundColor: colors.surfaceAlt },
            ]}
            resizeMode="cover"
            accessibilityLabel="Alert capture frame"
          />
        ) : null}
        {/* Resolve button — the web build has no write path, so it says so
            instead of offering a button that always fails. */}
        {!item.resolved && !canResolve ? (
          <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: spacing.md, fontSize: 16 }]}>
            Acknowledge this alert in the PigPulse mobile app.
          </Text>
        ) : !item.resolved ? (
          <Pressable
            onPress={(e) => {
              e.stopPropagation?.();
              void onResolve(item.id);
            }}
            disabled={resolving}
            accessibilityRole="button"
            accessibilityLabel="Acknowledge this alert"
            accessibilityHint="Marks this alert as resolved"
            style={[
              styles.resolveBtn,
              {
                backgroundColor: colors.accentSoft,
                borderRadius: radius.pill,
                marginTop: spacing.md,
                opacity: resolving ? 0.5 : 1,
              },
            ]}
          >
            {resolving ? (
              <ActivityIndicator size="small" color={colors.accent} />
            ) : (
              <>
                <CheckIcon size={14} color={colors.accent} />
                <Text
                  style={[
                    typography.body,
                    {
                      color: colors.accent,
                      fontSize: 16,
                      fontWeight: '600',
                      marginLeft: 6,
                    },
                  ]}
                >
                  Acknowledge
                </Text>
              </>
            )}
          </Pressable>
        ) : null}
      </View>
    </Pressable>

  );
});

function AlertsScreen() {
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;
  const tier = useBreakpoint();
  const { user } = useAuth();

  // Core state
  const [query, setQuery] = useState('');
  const [state, setState] = useState<LoadState>('loading');
  const [events, setEvents] = useState<EventItem[]>([]);
  const [reloadKey, setReloadKey] = useState(0);
  const [notifPermission, setNotifPermission] = useState<'unknown' | 'granted' | 'denied'>('unknown');
  const lastAlertId = useRef<string | null>(null);
  const [detail, setDetail] = useState<Record<string, unknown> | null>(null);
  /** True when the live read failed but cached rows are on screen. */
  const [liveError, setLiveError] = useState(false);
  /** Inline feedback for acknowledge / load-more / export failures. */
  const [actionError, setActionError] = useState<string | null>(null);

  // Filter state
  const [severityFilter, setSeverityFilter] = useState<SeverityFilter>('all');
  const [kindFilter, setKindFilter] = useState<KindFilter>('all');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [dateFilter, setDateFilter] = useState<DateFilter>('all');
  const [filtersOpen, setFiltersOpen] = useState(false);

  // Pagination state. `pagedEvents` holds rows fetched by "Load more" for the
  // filter key it was loaded under — a filter change discards them instead of
  // continuing to page 4 of a different query.
  const [page, setPage] = useState(1);
  const [pagedKey, setPagedKey] = useState<string | undefined>(undefined);
  const [pagedEvents, setPagedEvents] = useState<EventItem[]>([]);
  const [totalState, setTotalState] = useState<{ key: string; value: number | null } | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const perPage = 50;

  // Export state
  const [exporting, setExporting] = useState<'csv' | 'report' | null>(null);

  // Acknowledge state
  const [resolving, setResolving] = useState<string | null>(null);

  // Ask once for notification permission
  useEffect(() => {
    let alive = true;
    ensureNotificationPermission().then((granted) => {
      if (alive) setNotifPermission(granted ? 'granted' : 'denied');
    });
    return () => {
      alive = false;
    };
  }, []);

  // Notify on NEW alerts
  useEffect(() => {
    if (state !== 'ready' || events.length === 0) return;
    const newest = events[0];
    const id = newest?.id ? String(newest.id) : null;
    if (!id) return;
    if (lastAlertId.current === null) {
      lastAlertId.current = id;
      return;
    }
    if (id !== lastAlertId.current) {
      lastAlertId.current = id;
      void notifyAlert({
        id,
        type: newest.typeToken || undefined,
        message: newest.message,
        severity: newest.severityToken || undefined,
      });
    }
  }, [events, state]);

  // Build PocketBase filter string from active filters.
  // Severity is stored mixed-case in the live collection (`warning` lowercase
  // from the bridge, `CRITICAL` uppercase from older writers). PocketBase `=`
  // is case-sensitive and `~` is not, so `~` with a lowercased token matches
  // both instead of returning zero rows for WARNING.
  const pbFilter = useMemo(() => {
    const parts: string[] = [];
    if (severityFilter !== 'all') parts.push(`severity~'${severityFilter.toLowerCase()}'`);
    if (statusFilter === 'active') parts.push(`resolved=false`);
    if (statusFilter === 'resolved') parts.push(`resolved=true`);
    const cutoff = dateFilterToEpoch(dateFilter);
    if (cutoff > 0) parts.push(`timestamp>=${Math.floor(cutoff)}`);
    return parts.length > 0 ? parts.join(' && ') : undefined;
  }, [severityFilter, statusFilter, dateFilter]);
  const pagingKey = pbFilter ?? '';

  // Data subscription
  useEffect(() => {
    let mounted = true;
    let liveArrived = false;

    // Hydrate from cache — never overwrite a live response that already landed.
    void cacheGet<Record<string, unknown>[]>('alerts').then((hit) => {
      if (!mounted || liveArrived) return;
      if (!hit || !Array.isArray(hit.v)) return;
      setEvents(hit.v.map((r, i) => toEvent(String(r.id ?? i), r)));
      setState('ready');
    });

    // Live subscription
    const unsub = subscribeAlerts(
      (records) => {
        if (!mounted) return;
        liveArrived = true;
        setLiveError(false);
        setEvents(records.map((r, i) => toEvent(String(r.id ?? i), r)));
        setState('ready');
        void cacheSet('alerts', records);
      },
      () => {
        if (!mounted) return;
        setLiveError(true);
        setState((s) => (s === 'ready' ? s : 'error'));
      },
    );
    return () => {
      mounted = false;
      unsub();
    };
  }, [reloadKey]);

  // Fetch the exact server-filtered total (one row per request). A failure
  // leaves the total unknown instead of showing a stale count for a new filter.
  useEffect(() => {
    let alive = true;
    pbList('alerts', { sort: '-timestamp', perPage: 1, filter: pbFilter })
      .then((result) => {
        if (alive) setTotalState({ key: pagingKey, value: result.totalItems });
      })
      .catch(() => {
        if (alive) setTotalState({ key: pagingKey, value: null });
      });
    return () => {
      alive = false;
    };
  }, [pbFilter, pagingKey, reloadKey]);

  const totalItems = totalState && totalState.key === pagingKey ? totalState.value : null;

  // Merge live rows with rows fetched by "Load more" for the CURRENT filter.
  const allEvents = useMemo(() => {
    const extra = pagedKey === pagingKey ? pagedEvents : [];
    if (extra.length === 0) return events;
    const ids = new Set(events.map((e) => e.id));
    const unique = extra.filter((e) => !ids.has(e.id));
    return unique.length ? [...events, ...unique] : events;
  }, [events, pagedEvents, pagedKey, pagingKey]);

  // Client-side filtering (kind filter + text search applied on fetched data)
  const filtered = useMemo(() => {
    let result = allEvents;

    // Server-side filters already applied via subscription, but we re-filter
    // client-side for immediate responsiveness since the subscription may lag.
    if (severityFilter !== 'all') {
      result = result.filter(
        (e) => e.severityToken.toUpperCase() === severityFilter,
      );
    }
    if (kindFilter !== 'all') {
      result = result.filter((e) => e.kind === kindFilter);
    }
    if (statusFilter === 'active') {
      result = result.filter((e) => !e.resolved);
    } else if (statusFilter === 'resolved') {
      result = result.filter((e) => e.resolved);
    }
    if (dateFilter !== 'all') {
      const cutoff = dateFilterToEpoch(dateFilter) * 1000;
      result = result.filter((e) => {
        const ts = telemetryTime(e.raw.timestamp ?? e.raw.ts);
        return Number.isFinite(ts) && ts >= cutoff;
      });
    }
    if (query.trim()) {
      const q = query.toLowerCase();
      result = result.filter((e) => e.message.toLowerCase().includes(q));
    }

    return result;
  }, [query, allEvents, severityFilter, kindFilter, statusFilter, dateFilter]);

  // How many loaded rows match the SERVER filters — used for the honest
  // "Showing X of Y" line and for the Load more remainder.
  const serverMatched = useMemo(() => {
    let result = allEvents;
    if (severityFilter !== 'all') {
      result = result.filter((e) => e.severityToken.toUpperCase() === severityFilter);
    }
    if (statusFilter === 'active') result = result.filter((e) => !e.resolved);
    else if (statusFilter === 'resolved') result = result.filter((e) => e.resolved);
    if (dateFilter !== 'all') {
      const cutoff = dateFilterToEpoch(dateFilter) * 1000;
      result = result.filter((e) => {
        const ts = telemetryTime(e.raw.timestamp ?? e.raw.ts);
        return Number.isFinite(ts) && ts >= cutoff;
      });
    }
    return result.length;
  }, [allEvents, severityFilter, statusFilter, dateFilter]);

  // Load more handler. With an active server filter the first click loads
  // page 1 of that filtered query (the live subscription is unfiltered), so
  // rows 11–50 of a filtered result set are never skipped.
  const handleLoadMore = useCallback(async () => {
    if (loadingMore) return;
    setLoadingMore(true);
    try {
      // When the filter changed, start from the first page of the new query
      // (unfiltered live rows already cover page 1 of the unfiltered list).
      const sameKey = pagedKey === pagingKey;
      const effectivePage = sameKey ? page : pbFilter ? 0 : 1;
      const nextPage = effectivePage + 1;
      const result = await pbList('alerts', {
        sort: '-timestamp',
        perPage,
        page: nextPage,
        filter: pbFilter,
      });
      const newEvents = result.items.map((r, i) =>
        toEvent(String(r.id ?? `p${nextPage}-${i}`), r),
      );
      setPagedEvents((prev) => {
        const base = pagedKey === pagingKey ? prev : [];
        const ids = new Set(base.map((e) => e.id));
        return [...base, ...newEvents.filter((e) => !ids.has(e.id))];
      });
      setPagedKey(pagingKey);
      setPage(nextPage);
      setTotalState({ key: pagingKey, value: result.totalItems });
      setActionError(null);
    } catch {
      setActionError("Couldn't load more alerts. Check your connection and try again.");
    }
    setLoadingMore(false);
  }, [page, loadingMore, pbFilter, pagedKey, pagingKey]);

  // Resolve/acknowledge an alert
  const handleResolve = useCallback(
    async (alertId: string) => {
      if (resolving) return;
      setResolving(alertId);
      setActionError(null);
      try {
        await pbUpdate('alerts', alertId, {
          resolved: true,
          resolvedAt: Math.floor(Date.now() / 1000),
          resolvedBy: user?.email || user?.id || 'app-user',
        });
        setEvents((prev) =>
          prev.map((e) =>
            e.id === alertId ? { ...e, resolved: true, raw: { ...e.raw, resolved: true } } : e,
          ),
        );
        setPagedEvents((prev) =>
          prev.map((e) =>
            e.id === alertId ? { ...e, resolved: true, raw: { ...e.raw, resolved: true } } : e,
          ),
        );
      } catch {
        setActionError("Couldn't acknowledge the alert. Check your connection and try again.");
      }
      setResolving(null);
    },
    [resolving, user],
  );

  // Export handlers
  const handleExportCsv = useCallback(async () => {
    setExporting('csv');
    setActionError(null);
    try {
      const csv = await exportAlertsCsv(pbFilter);
      const date = new Date().toISOString().slice(0, 10);
      await shareData('PigPulse Alerts', csv, `pigpulse-alerts-${date}.csv`);
    } catch {
      setActionError("Couldn't export alerts. Check your connection and try again.");
    }
    setExporting(null);
  }, [pbFilter]);

  const handleExportReport = useCallback(async () => {
    setExporting('report');
    setActionError(null);
    try {
      const report = await generateSummaryReport();
      await shareData('PigPulse Report', report, 'pigpulse-report.txt');
    } catch {
      setActionError("Couldn't generate the summary report. Check your connection and try again.");
    }
    setExporting(null);
  }, []);

  const contentMax = tier === 'expanded' ? 880 : tier === 'medium' ? 720 : undefined;
  const remaining = totalItems === null ? null : Math.max(0, totalItems - serverMatched);
  const hasClientNarrowing = kindFilter !== 'all' || query.trim().length > 0;

  const severityChips = useMemo(() => {
    const open = allEvents.filter((e) => !e.resolved);
    const crit = open.filter((e) => e.status === 'alert').length;
    const warn = open.filter((e) => e.status === 'watch').length;
    // Unrecognised severities stay visible in the list but are not silently
    // counted as "info" here.
    const info = open.filter((e) => e.status === 'info' && e.severityRecognized).length;
    return [
      { key: 'crit', label: 'critical', count: crit, status: 'critical' as Status },
      { key: 'warn', label: 'warning', count: warn, status: 'watch' as Status },
      { key: 'info', label: 'info', count: info, status: 'info' as Status },
    ].filter((c) => c.count > 0);
  }, [allEvents]);

  return (
    <FocusFade>
    <View
      style={[
        styles.screen,
        { backgroundColor: colors.bg, paddingHorizontal: spacing.lg, paddingTop: spacing.lg },
      ]}
    >
      <View
        style={
          contentMax
            ? { width: '100%', maxWidth: contentMax, alignSelf: 'center', flex: 1 }
            : { flex: 1 }
        }
      >
        {/* Header row with title + export buttons */}
        <View style={styles.headerRow}>
          <View style={{ flex: 1 }}>
            <Text style={[typography.h1, { color: colors.textPrimary }]}>Alerts</Text>
            <Text
              style={[
                typography.bodySmall,
                { color: colors.textSecondary, marginTop: 4, fontSize: 16 },
              ]}
            >
              Alerts recorded by your devices, newest first
            </Text>
          </View>
          <View style={styles.exportRow}>
            <Pressable
              onPress={handleExportCsv}
              disabled={exporting !== null}
              accessibilityRole="button"
              accessibilityLabel="Export alerts as CSV"
              accessibilityHint="Downloads or shares all alert data as a CSV file"
              style={[
                styles.exportBtn,
                {
                  backgroundColor: colors.surfaceAlt,
                  borderRadius: radius.sm,
                  opacity: exporting === 'csv' ? 0.6 : 1,
                },
              ]}
            >
              {exporting === 'csv' ? (
                <ActivityIndicator size="small" color={colors.accent} />
              ) : (
                <Text style={[typography.body, { color: colors.accent, fontSize: 16, fontWeight: '600' }]}>
                  CSV
                </Text>
              )}
            </Pressable>
            <Pressable
              onPress={handleExportReport}
              disabled={exporting !== null}
              accessibilityRole="button"
              accessibilityLabel="Generate summary report"
              accessibilityHint="Creates and shares a weekly summary report"
              style={[
                styles.exportBtn,
                {
                  backgroundColor: colors.surfaceAlt,
                  borderRadius: radius.sm,
                  marginLeft: spacing.xs,
                  opacity: exporting === 'report' ? 0.6 : 1,
                },
              ]}
            >
              {exporting === 'report' ? (
                <ActivityIndicator size="small" color={colors.accent} />
              ) : (
                <Text style={[typography.body, { color: colors.accent, fontSize: 16, fontWeight: '600' }]}>
                  Report
                </Text>
              )}
            </Pressable>
          </View>
        </View>

        {/* Notification permission banner */}
        {notifPermission === 'denied' && Platform.OS !== 'web' ? (
          <View style={{ marginTop: spacing.sm, alignSelf: 'flex-start' }}>
            <ActionButton
              variant="secondary"
              onPress={() => {
                ensureNotificationPermission().then((granted) =>
                  setNotifPermission(granted ? 'granted' : 'denied'),
                );
              }}
              accessibilityLabel="Enable alert notifications"
              accessibilityHint="Allows PigPulse to notify you when a new alert arrives"
            >
              Enable notifications
            </ActionButton>
          </View>
        ) : null}

        {/* Live read failed but cached rows are on screen — say so. */}
        {state === 'ready' && liveError ? (
          <View
            accessibilityRole="alert"
            style={[
              styles.noticeBar,
              {
                backgroundColor: colors.watchSoft,
                borderRadius: radius.md,
                marginTop: spacing.sm,
                paddingLeft: spacing.md,
              },
            ]}
          >
            <Text
              style={[
                typography.bodySmall,
                { color: readableStatus(theme, colors.watch), flex: 1, fontSize: 16 },
              ]}
            >
              Live alerts unavailable — showing the last cached list.
            </Text>
            <Pressable
              onPress={() => setReloadKey((k) => k + 1)}
              accessibilityRole="button"
              accessibilityLabel="Retry loading live alerts"
              style={styles.noticeBtn}
            >
              <Text
                style={[
                  typography.body,
                  { color: readableStatus(theme, colors.watch), fontSize: 16, fontWeight: '700' },
                ]}
              >
                Retry
              </Text>
            </Pressable>
          </View>
        ) : null}

        {/* Action failure feedback (acknowledge / load more / export). */}
        {actionError ? (
          <View
            accessibilityRole="alert"
            style={[
              styles.noticeBar,
              {
                backgroundColor: colors.alertSoft,
                borderRadius: radius.md,
                marginTop: spacing.sm,
                paddingLeft: spacing.md,
              },
            ]}
          >
            <Text
              style={[
                typography.bodySmall,
                { color: readableStatus(theme, colors.alert), flex: 1, fontSize: 16 },
              ]}
            >
              {actionError}
            </Text>
            <Pressable
              onPress={() => setActionError(null)}
              accessibilityRole="button"
              accessibilityLabel="Dismiss error message"
              style={styles.noticeBtn}
            >
              <Text
                style={[
                  typography.body,
                  { color: readableStatus(theme, colors.alert), fontSize: 16, fontWeight: '700' },
                ]}
              >
                Dismiss
              </Text>
            </Pressable>
          </View>
        ) : null}

        {/* Severity summary — what is still open, strongest first */}
        {state === 'ready' && severityChips.length > 0 ? (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginTop: spacing.lg, rowGap: spacing.sm, columnGap: spacing.sm }}>
            {severityChips.map((chip) => {
              const tone = statusColor(colors, chip.status);
              return (
                <View
                  key={chip.key}
                  accessible
                  accessibilityLabel={`${chip.count} open ${chip.label} among loaded alerts`}
                  style={{
                    flexDirection: 'row',
                    alignItems: 'center',
                    backgroundColor: tone.bg,
                    borderRadius: radius.pill,
                    paddingVertical: spacing.sm - 1,
                    paddingHorizontal: spacing.md + 2,
                  }}
                >
                  <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: tone.fg, marginRight: spacing.sm }} />
                  <Text style={[typography.body, { color: readableStatus(theme, tone.fg), fontWeight: '700' }]}>
                    {chip.count} {chip.label}
                  </Text>
                </View>
              );
            })}
            <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16, flexBasis: '100%' }]}>
              Counts cover the loaded alerts only (newest first) — not the full history.
            </Text>
          </View>
        ) : null}

        {/* Search bar */}
        {state === 'ready' ? (
          <View
            style={[
              styles.searchBar,
              {
                backgroundColor: colors.surface,
                borderRadius: radius.md,
                marginTop: spacing.xl,
              },
            ]}
          >
            <SearchIcon size={16} color={colors.textMuted} />
            <TextInput
              value={query}
              onChangeText={setQuery}
              placeholder="Search alerts, e.g. fever, cough"
              placeholderTextColor={colors.textMuted}
              style={[
                typography.body,
                { color: colors.textPrimary, flex: 1, marginLeft: 9, fontSize: 16 },
              ]}
              accessibilityLabel="Search alerts"
            />
          </View>
        ) : (
          <View style={{ marginTop: spacing.xl }} />
        )}

        {/* Filter toggle */}
        {state === 'ready' ? (
          <View style={{ marginTop: spacing.sm }}>
            <Pressable
              onPress={() => setFiltersOpen((v) => !v)}
              accessibilityRole="button"
              accessibilityLabel={filtersOpen ? 'Hide filters' : 'Show filters'}
              style={[
                styles.filterToggle,
                {
                  backgroundColor: colors.surfaceAlt,
                  borderRadius: radius.sm,
                  paddingHorizontal: spacing.md,
                  paddingVertical: 10,
                  minHeight: 44,
                },
              ]}
            >
              <Text style={[typography.body, { color: colors.textPrimary, fontSize: 16, fontWeight: '600' }]}>
                {filtersOpen ? '▾ Filters' : '▸ Filters'}
              </Text>
              {(severityFilter !== 'all' || kindFilter !== 'all' || statusFilter !== 'all' || dateFilter !== 'all') ? (
                <View
                  style={[
                    styles.filterBadge,
                    { backgroundColor: colors.accent, borderRadius: radius.pill },
                  ]}
                >
                  <Text style={{ color: colors.onAccent, fontSize: 12, fontWeight: '700' }}>
                    Active
                  </Text>
                </View>
              ) : null}
            </Pressable>

            {/* Filter rows */}
            {filtersOpen ? (
              <View style={{ marginTop: spacing.sm }}>
                {/* Severity */}
                <Text style={[typography.bodySmall, { color: colors.textSecondary, fontSize: 16, marginBottom: 4 }]}>
                  Severity
                </Text>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: spacing.sm }}>
                  {(['all', 'CRITICAL', 'WARNING', 'INFO'] as SeverityFilter[]).map((v) => (
                    <FilterChip
                      key={v}
                      label={v === 'all' ? 'All' : v.charAt(0) + v.slice(1).toLowerCase()}
                      active={severityFilter === v}
                      onPress={() => setSeverityFilter(v)}
                      colors={colors}
                      spacing={spacing}
                      radius={radius}
                      typography={typography}
                    />
                  ))}
                </ScrollView>

                {/* Kind */}
                <Text style={[typography.bodySmall, { color: colors.textSecondary, fontSize: 16, marginBottom: 4 }]}>
                  Type
                </Text>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: spacing.sm }}>
                  {(['all', 'thermal', 'sound', 'system'] as KindFilter[]).map((v) => (
                    <FilterChip
                      key={v}
                      label={v === 'all' ? 'All' : v.charAt(0).toUpperCase() + v.slice(1)}
                      active={kindFilter === v}
                      onPress={() => setKindFilter(v)}
                      colors={colors}
                      spacing={spacing}
                      radius={radius}
                      typography={typography}
                    />
                  ))}
                </ScrollView>

                {/* Status */}
                <Text style={[typography.bodySmall, { color: colors.textSecondary, fontSize: 16, marginBottom: 4 }]}>
                  Status
                </Text>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: spacing.sm }}>
                  {(['all', 'active', 'resolved'] as StatusFilter[]).map((v) => (
                    <FilterChip
                      key={v}
                      label={v.charAt(0).toUpperCase() + v.slice(1)}
                      active={statusFilter === v}
                      onPress={() => setStatusFilter(v)}
                      colors={colors}
                      spacing={spacing}
                      radius={radius}
                      typography={typography}
                    />
                  ))}
                </ScrollView>

                {/* Date range */}
                <Text style={[typography.bodySmall, { color: colors.textSecondary, fontSize: 16, marginBottom: 4 }]}>
                  Date Range
                </Text>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: spacing.sm }}>
                  {([
                    ['all', 'All'],
                    ['today', 'Last 24h'],
                    ['7d', '7 Days'],
                    ['30d', '30 Days'],
                  ] as [DateFilter, string][]).map(([v, label]) => (
                    <FilterChip
                      key={v}
                      label={label}
                      active={dateFilter === v}
                      onPress={() => setDateFilter(v)}
                      colors={colors}
                      spacing={spacing}
                      radius={radius}
                      typography={typography}
                    />
                  ))}
                </ScrollView>

                {/* Reset filters */}
                {(severityFilter !== 'all' || kindFilter !== 'all' || statusFilter !== 'all' || dateFilter !== 'all') ? (
                  <Pressable
                    onPress={() => {
                      setSeverityFilter('all');
                      setKindFilter('all');
                      setStatusFilter('all');
                      setDateFilter('all');
                    }}
                    accessibilityRole="button"
                    accessibilityLabel="Reset all filters"
                    style={{ alignSelf: 'flex-start', minHeight: 44, justifyContent: 'center' }}
                  >
                    <Text style={[typography.body, { color: colors.alert, fontSize: 16, fontWeight: '600' }]}>
                      Reset Filters
                    </Text>
                  </Pressable>
                ) : null}
              </View>
            ) : null}
          </View>
        ) : null}

        {/* Count line */}
        {state === 'ready' && filtered.length > 0 ? (
          <Text
            style={[
              typography.bodySmall,
              {
                color: readableSecondary(theme),
                fontSize: 16,
                marginTop: spacing.sm,
                marginBottom: spacing.md,
              },
            ]}
          >
            {totalItems === null
              ? `Showing ${filtered.length} loaded alert${filtered.length === 1 ? '' : 's'}`
              : hasClientNarrowing
                ? `Showing ${filtered.length} matching of ${serverMatched} loaded · ${totalItems} total for these filters`
                : `Showing ${filtered.length} of ${totalItems} alerts`}
          </Text>
        ) : null}

        {/* Content */}
        {state === 'loading' ? (
          <Skeleton rows={4} />
        ) : state === 'error' ? (
          <ListGroup>
            <EmptyState
              icon={<AlertIcon size={18} color={colors.alert} />}
              title="Couldn't load alerts"
              message="Something went wrong reaching the data source. Check the connection and try again."
            />
            <View style={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.lg }}>
              <ActionButton
                variant="secondary"
                onPress={() => setReloadKey((k) => k + 1)}
                accessibilityLabel="Retry loading alerts"
                accessibilityHint="Reloads the alerts list"
              >
                Retry
              </ActionButton>
            </View>
          </ListGroup>
        ) : filtered.length === 0 ? (
          <ListGroup>
            <EmptyState
              icon={<ThermometerIcon size={18} color={colors.accent} />}
              title={query ? 'No matching alerts' : 'No alerts yet'}
              message={
                query
                  ? 'Try a different search term or adjust the filters.'
                  : 'Alerts recorded by your devices will appear here.'
              }
            />
          </ListGroup>
        ) : (
          <FlatList
            data={filtered}
            keyExtractor={(item) => item.id}
            initialNumToRender={6}
            maxToRenderPerBatch={8}
            windowSize={7}
            removeClippedSubviews={Platform.OS === 'android'}
            showsVerticalScrollIndicator={false}
            contentContainerStyle={{ paddingBottom: spacing.xxl * 2 + 66 }}
            renderItem={({ item }) => (
              <AlertCard
                item={item}
                resolving={resolving === item.id}
                canResolve={Platform.OS !== 'web'}
                onOpen={setDetail}
                onResolve={handleResolve}
              />
            )}
            ListFooterComponent={
              (remaining === null || remaining > 0) ? (
                <Pressable
                  onPress={handleLoadMore}
                  disabled={loadingMore}
                  accessibilityRole="button"
                  accessibilityLabel={
                    remaining === null
                      ? 'Load more alerts'
                      : `Load more alerts, ${remaining} remaining`
                  }
                  style={[
                    styles.loadMoreBtn,
                    {
                      backgroundColor: colors.surfaceAlt,
                      borderRadius: radius.md,
                      marginTop: spacing.sm,
                    },
                  ]}
                >
                  {loadingMore ? (
                    <ActivityIndicator size="small" color={colors.accent} />
                  ) : (
                    <Text
                      style={[
                        typography.body,
                        { color: colors.accent, fontSize: 16, fontWeight: '600' },
                      ]}
                    >
                      Load More{remaining !== null ? ` (${remaining} remaining)` : ''}
                    </Text>
                  )}
                </Pressable>
              ) : null
            }
          />
        )}
      </View>
      <AlertDetail
        alert={detail}
        visible={detail !== null}
        onClose={() => setDetail(null)}
      />
    </View>
    </FocusFade>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  headerRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
  },
  exportRow: { flexDirection: 'row', alignItems: 'center', marginTop: 4 },
  exportBtn: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    minHeight: 44,
    minWidth: 44,
    justifyContent: 'center',
    alignItems: 'center',
  },
  searchBar: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 12,
    paddingHorizontal: 14,
  },
  filterToggle: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
  },
  filterBadge: { marginLeft: 8, paddingHorizontal: 8, paddingVertical: 2 },
  chip: {},
  eventCard: {},
  eventTop: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  resolvedBadge: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  resolveBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 10,
    paddingHorizontal: 16,
    minHeight: 44,
    alignSelf: 'flex-start',
  },
  frame: { width: '100%', height: 180, borderRadius: 14, borderCurve: 'continuous' },
  loadMoreBtn: {
    paddingVertical: 14,
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 44,
  },
  noticeBar: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 6,
    marginBottom: 2,
  },
  noticeBtn: {
    minHeight: 44,
    minWidth: 44,
    paddingHorizontal: 12,
    justifyContent: 'center',
    alignItems: 'center',
  },
});

// Memoized: switching tabs rebuilds the navigator's screen elements, which would
// otherwise re-render every tab (including the ones you cannot see).
export default memo(AlertsScreen);
