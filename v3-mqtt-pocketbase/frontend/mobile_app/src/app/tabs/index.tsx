import React, { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { RefreshControl, ScrollView, Text, TouchableOpacity, View, StyleSheet } from 'react-native';
import { useFocusEffect, useIsFocused, useRouter } from 'expo-router';

import { useTheme, readableSecondary, readableStatus, type Status, type ThemeColors } from '../../theme';
import { resolveSelectedSource } from '../../utils/pocketbase';
import {
  MaintenanceNotice,
  describeFaults,
  diagnosticsLine,
} from '../../components/MaintenanceNotice';
import {
  usePocketbaseRealtime,
  type ConnectionStatus,
  type TelemetryFrame,
} from '../../hooks/usePocketbaseRealtime';
import { useBreakpoint } from '../../hooks/useBreakpoint';
import { usePiThermal } from '../../hooks/usePiThermal';
import {
  BrandWordmark,
  Badge,
  Card,
  Disclosure,
  ListGroup,
  ListRow,
  ScreenHeader,
  SectionHeader,
  Skeleton,
  EmptyState,
  StatusSpectrum,
  ThermalHero,
  ThermometerIcon,
  WarningIcon,
  NAV_HEIGHT,
  type SpectrumItem,
  FocusFade,
} from '../../components/primitives';
import type { ThermalHeroState } from '../../components/primitives/ThermalHero';
import { playSound } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';
import { telemetryTime } from '../../utils/telemetry-time';
import { subscribeDeviceNames } from '../../utils/pocketbase-data';
import { loadFarmerSetup } from '../../utils/setupStore';
import {
  LEGACY_ALERT_C,
  LEGACY_WATCH_C,
  legacyDisplayBand,
  readDeviceValue,
  reportedStatus,
  summarizeDevices,
  usableNumber,
  type ReportedStatus,
} from '../../utils/home-telemetry';

/**
 * Home (lane B6).
 *
 * HONESTY CONTRACT — this screen reports DEVICE MONITORING, never a herd-health
 * verdict:
 *   - Every summary number is a count of DEVICES keyed by the device's OWN
 *     reported status. There is no "healthy pigs" figure and no demo data.
 *   - A device with no explicit reported status is `unknown` — it is never
 *     promoted to healthy by a temperature heuristic.
 *   - A barn SCENE centre is shown as a scene reading; it is never compared to a
 *     clinical temperature threshold and never sets a device status.
 *   - Legacy temperature thresholds survive only as a muted, labelled DISPLAY
 *     note on a device-REPORTED temperature.
 */

// ── Presentation helpers ───────────────────────────────────────────

/** Map an explicit device-reported status onto a theme Status token. */
function statusFor(reported: ReportedStatus): Status {
  switch (reported) {
    case 'normal':
      return 'healthy';
    case 'watch':
      return 'watch';
    case 'alert':
      return 'alert';
    default:
      return 'neutral';
  }
}

type Tone = 'good' | 'warn' | 'bad' | 'idle';

/** Transport/polling label + tone — deliberately separate from sensor freshness. */
function transportView(status: ConnectionStatus): { label: string; tone: Tone } {
  switch (status) {
    case 'connected':
      return { label: 'Live', tone: 'good' };
    case 'connecting':
      return { label: 'Connecting', tone: 'idle' };
    case 'empty':
      return { label: 'No records', tone: 'idle' };
    case 'stale':
      return { label: 'Stored data', tone: 'warn' };
    case 'error':
      return { label: 'Error', tone: 'bad' };
    default:
      return { label: 'Offline', tone: 'bad' };
  }
}

function toneColors(colors: ThemeColors, tone: Tone): { fg: string; bg: string } {
  switch (tone) {
    case 'good':
      return { fg: colors.healthy, bg: colors.healthySoft };
    case 'warn':
      return { fg: colors.watch, bg: colors.watchSoft };
    case 'bad':
      return { fg: colors.alert, bg: colors.alertSoft };
    default:
      return { fg: colors.info, bg: colors.infoSoft };
  }
}

function formatTimestamp(value: string | undefined): string {
  if (!value) return '—';
  try {
    const timestamp = telemetryTime(value);
    if (!Number.isFinite(timestamp)) return 'Time unavailable';
    return new Date(timestamp).toLocaleString(undefined, {
      month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
    });
  } catch {
    return value;
  }
}

/**
 * The device-row reading.
 *
 * A device-REPORTED `temperature` is shown plain. A thermal row shows its scene
 * centre labelled "scene temp" (the MLX90640 frames a barn scene, not a pig).
 * Anything absent/zero renders "—": PocketBase stores an absent field as 0, so
 * zero is "no reading", never a measurement.
 */
function deviceReading(frame: TelemetryFrame | undefined): { value: string; qualifier?: string } {
  const { kind, value } = readDeviceValue(frame ?? {});
  if (kind === null || value === null) return { value: '—' };
  const text = `${value.toFixed(1)}°C`;
  if (kind === 'scene') return { value: text, qualifier: 'scene temp' };
  if (kind === 'ambient') return { value: text, qualifier: 'ambient' };
  return { value: text };
}

/**
 * A muted, labelled note for a device-REPORTED temperature that the legacy
 * thresholds would have flagged. DISPLAY ONLY — it never sets a device status
 * and never feeds a count.
 */
function legacyNote(frame: TelemetryFrame | undefined): string | null {
  const { kind, value } = readDeviceValue(frame ?? {});
  if (kind !== 'temperature' || value === null) return null;
  const band = legacyDisplayBand(value);
  if (!band || band === 'normal') return null;
  return `legacy ${band}`;
}

function FreshnessBadge({ band }: { band: 'fresh' | 'aging' | 'stale' | 'unknown' }) {
  const label =
    // This band is the PocketBase telemetry stream, not the Pi console
    // frames (the thermal hero reports those separately).
    band === 'fresh' ? 'Telemetry fresh'
      : band === 'aging' ? 'Telemetry aging'
        : band === 'stale' ? 'Telemetry stale'
          : 'Telemetry age unknown';
  const status: Status =
    band === 'fresh' ? 'healthy' : band === 'aging' ? 'watch' : band === 'stale' ? 'alert' : 'neutral';
  return <Badge label={label} status={status} />;
}

function SummaryCell({ label, value, color }: { label: string; value: number; color: string }) {
  const theme = useTheme();
  const { typography, spacing } = theme;
  return (
    <View
      style={{ flex: 1, paddingRight: spacing.sm }}
      accessible
      accessibilityLabel={`${label}: ${value}`}
    >
      <Text style={[typography.stat, { color, fontVariant: ['tabular-nums'] }]}>{value}</Text>
      <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 2 }]} numberOfLines={1}>
        {label}
      </Text>
    </View>
  );
}

/** Word that accompanies a device's status colour. */
function statusWord(status: Status): string {
  switch (status) {
    case 'healthy':
      return 'Normal';
    case 'watch':
      return 'Watch';
    case 'alert':
      return 'Alert';
    default:
      return 'No status';
  }
}

type DeviceRow = {
  id: string;
  name: string;
  temp: string;
  note: string;
  status: Status;
  trend: number[];
};

function HomeScreen() {
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;
  const router = useRouter();
  const tier = useBreakpoint();

  const {
    telemetry,
    deviceIds,
    connectionStatus,
    lastError,
    freshness,
    reconnect,
    now,
  } = usePocketbaseRealtime();

  const [minShown, setMinShown] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [farmName, setFarmName] = useState('');
  const [penName, setPenName] = useState('');
  const [deviceNames, setDeviceNames] = useState<Record<string, string>>({});
  const refreshTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => {
    if (refreshTimer.current) clearTimeout(refreshTimer.current);
  }, []);

  // Skeleton: at least 300 ms so it never flashes, then for as long as the
  // connection is genuinely still being established and no device has
  // reported yet. No artificial maximum hides an unfinished load.
  useEffect(() => {
    const min = setTimeout(() => setMinShown(true), 300);
    return () => clearTimeout(min);
  }, []);
  const showSkeleton = !minShown || (connectionStatus === 'connecting' && deviceIds.length === 0);

  // Saved farm / pen names from setup — re-read on focus so a rename shows here.
  useFocusEffect(
    useCallback(() => {
      let mounted = true;
      loadFarmerSetup()
        .then((setup) => {
          if (!mounted) return;
          setFarmName(setup.farmName);
          setPenName(setup.penName);
        })
        .catch(() => { /* keep defaults */ });
      return () => { mounted = false; };
    }, []),
  );

  // Human device names from the PocketBase `devices` collection.
  useEffect(() => {
    const unsub = subscribeDeviceNames(setDeviceNames);
    return unsub;
  }, []);

  // Derive device rows from realtime telemetry.
  const devices: DeviceRow[] = useMemo(() => {
    return deviceIds.map((id) => {
      const frame = telemetry[id];
      const name = deviceNames[id] ?? String(frame?.deviceId || id);
      const reading = deviceReading(frame);
      const stamp = formatTimestamp(frame?.timestamp);
      const legacy = legacyNote(frame);
      const note = [reading.qualifier, stamp, legacy].filter(Boolean).join(' · ');
      return {
        id,
        name,
        temp: reading.value,
        note,
        status: statusFor(reportedStatus(frame ?? {})),
        trend: [], // Sparkline needs historical frames; empty for now
      };
    });
  }, [deviceIds, telemetry, deviceNames]);

  // Device monitoring counts only — never a herd-health verdict.
  // `now` is the hook's ticking clock (it advances every 5 s), so the summary
  // ages against a stable instant instead of calling Date.now() during render.
  const summary = useMemo(() => summarizeDevices(telemetry, now), [telemetry, now]);
  const hasDevices = devices.length > 0;
  const needsReview = summary.status.watch + summary.status.alert;
  const reportedCount = summary.status.normal + summary.status.watch + summary.status.alert;

  const transport = transportView(connectionStatus);
  const tone = toneColors(colors, transport.tone);
  const topAlert = devices.find((d) => d.status === 'alert');
  const title = farmName || 'Overview';

  const subtitle =
    connectionStatus === 'error'
      ? 'Connection unavailable · showing last known readings'
      : connectionStatus === 'stale'
        ? 'Stored readings · waiting for fresh sensor data'
        : connectionStatus === 'empty'
          ? 'Connected · no telemetry records yet'
          : connectionStatus === 'connecting'
            ? 'Connecting to PocketBase…'
            : hasDevices
              ? `${devices.length} device${devices.length !== 1 ? 's' : ''} reporting`
              : 'No devices reporting';

  // Live barn status via the shared hook (console frames or fresh PB rows).
  const isFocused = useIsFocused();
  const pi = usePiThermal({ enabled: isFocused, tickMs: 2000 });
  const piLive = pi.live || pi.pbFresh;
  const piStale = !piLive && !!pi.pbStats;
  // The thermal tile headline uses the SAME zero-guard as the device rows: the
  // live console frame's scene centre, else the stored PB `center` (the guard
  // strips `bodyTemp`, so `center` is the only usable value) — never a fake 0.0°.
  const piTemp =
    usableNumber(pi.live && pi.frame ? pi.frame.center : undefined) ?? usableNumber(pi.pbStats?.center);

  const onRefresh = () => {
    setRefreshing(true);
    reconnect();
    if (refreshTimer.current) clearTimeout(refreshTimer.current);
    refreshTimer.current = setTimeout(() => setRefreshing(false), 1200);
  };

  // Plain-language notice when something is genuinely not working, so the app
  // never looks healthy while the box is silent. Derived from measured state
  // only — it never invents a diagnosis.
  const maintenanceFault = describeFaults({
    connectionStatus,
    thermalLive: piLive,
    hasStoredThermal: !!pi.pbStats,
    deviceCount: devices.length,
  });
  // Diagnostics get shared with the maintainer: never include user:pass@.
  const pbUrlForDiagnostics =
    (resolveSelectedSource().base ?? '').replace(/\/\/[^/@]*@/, '//') || undefined;

  const contentMax = tier === 'expanded' ? 1100 : tier === 'medium' ? 720 : undefined;
  const penColumns = tier === 'expanded' ? 3 : tier === 'medium' ? 2 : 1;

  const deviceRows = useMemo(() => {
    const rows: DeviceRow[][] = [];
    for (let i = 0; i < devices.length; i += penColumns) {
      rows.push(devices.slice(i, i + penColumns));
    }
    return rows;
  }, [devices, penColumns]);

  const heroState: ThermalHeroState = piLive ? 'live' : piStale ? 'stale' : 'offline';
  const heroMessage = piStale
    ? 'Showing the last stored scene reading.'
    : 'No live thermal frame from the Pi console.';
  const heroLabel = piLive
    ? 'pi-thermal-01 · scene temp · live'
    : piStale
      ? 'pi-thermal-01 · last stored scene reading'
      : 'pi-thermal-01';
  const heroPixels =
    piLive && pi.frame && Array.isArray(pi.frame.pixels) ? pi.frame.pixels : null;

  const statusItems: SpectrumItem[] = useMemo(
    () => [
      { key: 'normal', label: 'normal', count: summary.status.normal, status: 'healthy' },
      { key: 'watch', label: 'watch', count: summary.status.watch, status: 'watch' },
      { key: 'alert', label: 'alert', count: summary.status.alert, status: 'alert' },
      { key: 'unknown', label: 'no status', count: summary.status.unknown, status: 'neutral' },
    ],
    [summary.status.normal, summary.status.watch, summary.status.alert, summary.status.unknown],
  );
  const openThermal = useCallback(() => router.push('/thermal'), [router]);

  const renderDevice = (device: DeviceRow, rowIdx: number) => (
    <ListRow
      title={device.name}
      subtitle={device.note}
      value={device.temp}
      statusLabel={statusWord(device.status)}
      status={device.status}
      trend={device.trend}
      index={rowIdx}
    />
  );

  return (
    <FocusFade>
    <ScrollView
      style={{ backgroundColor: colors.bg, flex: 1 }}
      contentContainerStyle={[
        { padding: spacing.lg, paddingTop: spacing.md, paddingBottom: NAV_HEIGHT + spacing.xxl * 2 },
        contentMax ? { width: '100%', maxWidth: contentMax, alignSelf: 'center' } : null,
      ]}
      showsVerticalScrollIndicator={false}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.accent} />
      }
    >
      {/* Header */}
      <ScreenHeader
        title={title}
        subtitle={subtitle}
        top={
          <View style={styles.topRow}>
            {/* The official wordmark from the brand PDFs — the light and dark
                artwork are swapped by the app's own theme. */}
            <BrandWordmark height={34} />
            <View
              style={[styles.pill, { backgroundColor: tone.bg, borderRadius: radius.pill }]}
              accessible
              accessibilityLabel={`Connection: ${transport.label}`}
            >
              <View style={[styles.dot, { backgroundColor: tone.fg }]} />
              <Text style={[typography.label, { color: readableStatus(theme, tone.fg) }]}>{transport.label}</Text>
            </View>
          </View>
        }
      >
        {hasDevices ? (
          <View style={{ marginTop: spacing.sm }}>
            <FreshnessBadge band={freshness.band} />
          </View>
        ) : null}
      </ScreenHeader>

      {maintenanceFault ? (
        <MaintenanceNotice
          fault={maintenanceFault}
          diagnostics={diagnosticsLine({
            pbUrl: pbUrlForDiagnostics,
            connectionStatus,
            thermalLive: piLive,
            deviceCount: devices.length,
          })}
        />
      ) : null}

      {/* Connection error detail */}
      {lastError ? (
        <TouchableOpacity
          activeOpacity={0.7}
          onPress={reconnect}
          style={[
            styles.errorBar,
            { backgroundColor: colors.alertSoft, borderRadius: radius.md, marginTop: spacing.md },
          ]}
          accessibilityRole="button"
          accessibilityLabel={`Connection error: ${lastError}. Tap to retry.`}
        >
          <WarningIcon size={18} color={colors.alert} />
          <Text style={[typography.bodySmall, { color: readableStatus(theme, colors.alert), flex: 1, marginLeft: spacing.sm }]}>
            {lastError} — tap to retry
          </Text>
        </TouchableOpacity>
      ) : null}

      {/* Hero: the live barn thermal scene */}
      <View style={{ marginTop: spacing.md }}>
        <ThermalHero
          pixels={heroPixels}
          min={pi.frame?.min}
          max={pi.frame?.max}
          state={heroState}
          temp={typeof piTemp === 'number' ? piTemp : null}
          deviceLabel={heroLabel}
          message={heroMessage}
          aspectRatio={tier === 'compact' ? 1.45 : 2.2}
          onPress={openThermal}
        />
      </View>

      {/* Device monitoring summary — device counts, not a herd-health verdict */}
      <Card style={{ marginTop: spacing.lg }}>
        <Text style={[typography.headline, { color: colors.textPrimary }]}>Device monitoring</Text>
        <View style={styles.summaryRow}>
          <SummaryCell label="Devices" value={summary.total} color={colors.textPrimary} />
          <SummaryCell label="Reported" value={reportedCount} color={colors.textPrimary} />
          <SummaryCell
            label="Needs review"
            value={needsReview}
            color={needsReview > 0 ? colors.alert : readableSecondary(theme)}
          />
        </View>
        <StatusSpectrum items={statusItems} />
        <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: spacing.lg }]}>
          Freshness: {summary.freshness.fresh} fresh · {summary.freshness.aging} aging ·{' '}
          {summary.freshness.stale} stale · {summary.freshness.unknown} untimed
        </Text>
        <Text style={[typography.footnote, { color: readableSecondary(theme), marginTop: spacing.xs }]}>
          Counts come from devices and their own reported status — not a herd-health score.
        </Text>
      </Card>

      {!hasDevices && connectionStatus !== 'error' ? (
        <TouchableOpacity
          activeOpacity={0.6}
          style={[styles.waitBar, { marginTop: spacing.sm }]}
          onPress={() => {
            playSound('tap');
            haptic('light');
            router.push('/setup');
          }}
          accessibilityRole="button"
          accessibilityLabel="Waiting for the first telemetry record"
          accessibilityHint="Opens the connection setup screen"
        >
          <Text style={[typography.body, { color: readableSecondary(theme) }]}>
            {connectionStatus === 'empty'
              ? 'No telemetry records yet — devices have not reported'
              : 'Connect to PocketBase to receive device telemetry'}
          </Text>
        </TouchableOpacity>
      ) : null}

      {/* Needs attention */}
      {topAlert ? (
        <View style={{ marginTop: spacing.xl }}>
          <SectionHeader title="Needs attention" />
          <ListGroup>
            <ListRow
              title={topAlert.name}
              subtitle={topAlert.note}
              value={topAlert.temp}
              statusLabel={statusWord(topAlert.status)}
              status="alert"
            />
          </ListGroup>
        </View>
      ) : null}

      {/* Devices / pens grid */}
      <View style={{ marginTop: spacing.xl }}>
        <SectionHeader
          title={devices.length > 0 ? 'Devices' : penName || 'Pens'}
          trailing={devices.length > 0 ? `${devices.length} monitored` : undefined}
        />
        {showSkeleton ? (
          <Skeleton rows={penColumns === 1 ? 4 : 3} />
        ) : devices.length === 0 ? (
          <ListGroup>
            <EmptyState
              icon={<ThermometerIcon size={22} color={colors.accent} />}
              title="No devices reporting"
              message={
                connectionStatus === 'empty'
                  ? 'Connected, but no telemetry records exist yet.'
                  : 'Connect to PocketBase to receive device telemetry.'
              }
            />
          </ListGroup>
        ) : penColumns === 1 ? (
          <ListGroup>
            {devices.map((device, i) => (
              <React.Fragment key={device.id}>{renderDevice(device, i)}</React.Fragment>
            ))}
          </ListGroup>
        ) : (
          <View>
            {deviceRows.map((row, rowIdx) => (
              <View key={`row-${rowIdx}`} style={styles.gridRow}>
                {row.map((device) => (
                  <View key={device.id} style={{ flex: 1, paddingHorizontal: spacing.sm / 2 }}>
                    <ListGroup>{renderDevice(device, rowIdx)}</ListGroup>
                  </View>
                ))}
                {row.length < penColumns
                  ? Array.from({ length: penColumns - row.length }).map((_, i) => (
                      <View key={`fill-${i}`} style={{ flex: 1, paddingHorizontal: spacing.sm / 2 }} />
                    ))
                  : null}
              </View>
            ))}
          </View>
        )}
      </View>

      {/* Fine print — kept one tap away, never removed */}
      <View style={{ marginTop: spacing.xl }}>
        <Disclosure title="About these numbers">
          <Text style={[typography.footnote, { color: readableSecondary(theme) }]}>
            Freshness compares the newest recorded timestamp only; the schema carries no
            producer-age or clock-quality field, so a skewed device clock cannot be detected here.
          </Text>
          <Text style={[typography.footnote, { color: readableSecondary(theme), marginTop: spacing.sm }]}>
            Legacy display thresholds ({LEGACY_WATCH_C.toFixed(1)}/{LEGACY_ALERT_C.toFixed(1)}°C)
            label a device-REPORTED temperature only — never a device status or a count, and never
            applied to a scene or ambient reading.
          </Text>
        </Disclosure>
      </View>
    </ScrollView>
    </FocusFade>
  );
}

const styles = StyleSheet.create({
  topRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  pill: { flexDirection: 'row', alignItems: 'center', paddingVertical: 6, paddingHorizontal: 12 },
  dot: { width: 7, height: 7, borderRadius: 4, marginRight: 6 },
  errorBar: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 12,
    paddingHorizontal: 14,
    minHeight: 44,
  },
  waitBar: { minHeight: 44, justifyContent: 'center' },
  summaryRow: { flexDirection: 'row', marginTop: 14, marginBottom: 18 },
  gridRow: { flexDirection: 'row', marginHorizontal: -6, marginBottom: 12 },
});

// Memoized: switching tabs rebuilds the navigator's screen elements, which would
// otherwise re-render every tab (including the ones you cannot see).
export default memo(HomeScreen);
