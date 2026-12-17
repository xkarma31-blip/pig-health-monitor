/**
 * Public demo — no login, read-only, live data.
 *
 * Served on EAS Hosting (Cloudflare) at /public-demo. It uses only the public
 * same-origin API routes (/api/pi, /api/telemetry), which carry the server-side
 * key — no credentials reach the browser. It is a screening/demo surface, not a
 * clinical instrument.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Platform, ScrollView, StyleSheet, Text, View } from 'react-native';
import { Link } from 'expo-router';
import { useTheme, readableSecondary, readableStatus, statusColor } from '../theme';
import { BrandWordmark, Card, ScreenHeader } from '../components/primitives';

type Esp = { connected?: boolean; peer?: string; nonzeroPct?: number; rate?: number };
type Cough = {
  enabled?: boolean;
  aggregate?: { verdict?: string; windows?: number; rate_pct?: number | null };
};
type TelemetryRow = {
  deviceId?: string; center?: number; ambient?: number; timestamp?: number; created?: string;
};
type ThermalFrame = {
  center?: number; max?: number; ambient?: number; fps?: number; ts?: number; ok?: boolean;
};
type AlertRow = { type?: string; deviceId?: string; message?: string; created?: string };

const REFRESH_MS = 10_000;

async function getJSON<T>(path: string): Promise<T | null> {
  try {
    const res = await fetch(path, { cache: 'no-store' });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

export default function PublicDemoScreen() {
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;
  const [esp, setEsp] = useState<Esp | null>(null);
  const [cough, setCough] = useState<Cough | null>(null);
  const [frame, setFrame] = useState<ThermalFrame | null>(null);
  const [thermal, setThermal] = useState<TelemetryRow | null>(null);
  const [alerts, setAlerts] = useState<AlertRow[]>([]);
  const [updated, setUpdated] = useState<string>('—');
  const [now, setNow] = useState(() => Date.now());

  const refresh = useCallback(async () => {
    const [e, c, f, t, a] = await Promise.all([
      getJSON<Esp>('/api/pi?ep=esp/status'),
      getJSON<Cough>('/api/pi?ep=cough/api/status'),
      getJSON<ThermalFrame>('/api/pi?ep=data'),
      getJSON<{ items?: TelemetryRow[] }>(
        '/api/telemetry?collection=telemetry&perPage=10&sort=-timestamp',
      ),
      getJSON<{ items?: AlertRow[] }>(
        '/api/telemetry?collection=alerts&perPage=10&sort=-created',
      ),
    ]);
    setEsp(e);
    setCough(c);
    setFrame(f);
    const rows = t?.items ?? [];
    setThermal(rows.find((r) => r.deviceId === 'pi-thermal-01') ?? rows[0] ?? null);
    // Hide the two known test/verification artifacts from the public demo.
    setAlerts(
      (a?.items ?? []).filter(
        (x) => x.type !== 'VERIFICATION' && !/0\.0000/.test(x.message || ''),
      ),
    );
    setUpdated(new Date().toLocaleTimeString());
  }, []);

  useEffect(() => {
    if (Platform.OS !== 'web') return;
    // Schedule the first load outside the effect body so the state flip happens
    // in an async callback (avoids cascading renders / the lint rule).
    const first = setTimeout(() => void refresh(), 0);
    const id = setInterval(() => {
      setNow(Date.now());
      void refresh();
    }, REFRESH_MS);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, [refresh]);

  if (Platform.OS !== 'web') {
    return (
      <View style={[styles.center, { backgroundColor: colors.bg }]}>
        <Text style={{ color: colors.textPrimary }}>Open this page in a browser.</Text>
      </View>
    );
  }

  const live = esp?.connected === true;
  const pct = Number(esp?.nonzeroPct ?? 0);
  const coughActive = cough?.enabled === true && !!cough.aggregate;
  const verdict = cough?.aggregate?.verdict ?? '—';
  const windows = cough?.aggregate?.windows ?? 0;
  const rate = cough?.aggregate?.rate_pct;
  const frameAgeS = frame && frame.ts ? Math.max(0, (now - frame.ts) / 1000) : null;

  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={styles.wrap}>
      <ScreenHeader
        title="Public demo"
        subtitle="Read-only · screening only, not a clinical device"
        top={<BrandWordmark height={26} />}
      />

      <DemoCard title="Barn mic">
        <Row k="Ingest" v={live ? 'LIVE' : 'OFFLINE'} tone={live ? 'ok' : 'bad'} />
        <Row k="Peer" v={esp?.peer || '—'} />
        <Row k="Signal (non-zero)" v={`${pct.toFixed(1)} %`} last />
        <View style={[styles.bar, { backgroundColor: colors.divider, borderRadius: radius.pill }]}>
          <View
            style={{
              height: '100%',
              width: `${Math.max(0, Math.min(100, pct))}%`,
              backgroundColor: colors.accent,
              borderRadius: radius.pill,
            }}
          />
        </View>
      </DemoCard>

      <DemoCard title="Thermal scene">
        <Row k="Centre" v={frame?.center ?? thermal?.center} big />
        <Row k="Max" v={frame?.max} />
        <Row k="Ambient" v={frame?.ambient ?? thermal?.ambient} />
        <Row k="Frame rate" v={frame?.fps} />
        <Row k="Frame age" v={frameAgeS !== null ? `${frameAgeS.toFixed(1)} s` : '—'} />
        <Row k="Status" v={frame?.ok ? 'frame valid' : 'no valid frame'} last />
        <Text style={[typography.footnote, { color: readableSecondary(theme), marginTop: spacing.md }]}>
          Scene screening only. A scene-centre value is not an animal temperature.
        </Text>
      </DemoCard>

      <DemoCard title="Cough classifier">
        <Row k="State" v={coughActive ? 'ACTIVE' : 'OFFLINE'} tone={coughActive ? 'ok' : 'bad'} />
        <Row k="Verdict (60 s)" v={verdict} />
        <Row k="Windows scored" v={String(windows)} />
        <Row k="Over threshold" v={rate !== null && rate !== undefined ? `${rate.toFixed(1)} %` : '—'} last />
        <Text style={[typography.footnote, { color: readableSecondary(theme), marginTop: spacing.md }]}>
          Ranks, does not diagnose. At the operating threshold there are false positives.
        </Text>
      </DemoCard>

      <DemoCard title="Recent alerts">
        {alerts.length === 0 ? (
          <Text style={[typography.bodySmall, { color: readableSecondary(theme) }]}>No alerts recorded.</Text>
        ) : (
          alerts.map((a, i) => (
            <View
              key={`${a.created}-${i}`}
              style={{
                backgroundColor: statusColor(colors, 'watch').bg,
                borderRadius: radius.md,
                borderCurve: 'continuous',
                padding: spacing.md,
                marginTop: i === 0 ? 0 : spacing.sm,
              }}
            >
              <Text style={[typography.bodySmall, { color: colors.textPrimary, fontWeight: '700' }]}>
                {a.type || 'ALERT'} · {a.deviceId || ''}
              </Text>
              <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 2 }]} numberOfLines={3}>
                {a.message || ''}
              </Text>
            </View>
          ))
        )}
      </DemoCard>

      <Text style={[typography.footnote, { color: readableSecondary(theme), textAlign: 'center', marginTop: spacing.xs }]}>
        Updated {updated} · refreshes every {REFRESH_MS / 1000} s
      </Text>
      <Link href="/web" style={[typography.body, styles.link, { color: colors.accent }]}>Technician sign-in</Link>
    </ScrollView>
  );
}

function DemoCard({ title, children }: { title: string; children: React.ReactNode }) {
  const { colors, spacing, typography } = useTheme();
  return (
    <View style={{ marginBottom: spacing.lg }}>
      <Text accessibilityRole="header" style={[typography.sectionTitle, { color: colors.textPrimary, marginBottom: spacing.sm, paddingHorizontal: spacing.xs }]}>
        {title}
      </Text>
      <Card>{children}</Card>
    </View>
  );
}

function Row({ k, v, tone, big, last }: { k: string; v: string | number | null | undefined; tone?: 'ok' | 'bad'; big?: boolean; last?: boolean }) {
  const theme = useTheme();
  const { colors, typography } = theme;
  const color =
    tone === 'ok'
      ? readableStatus(theme, colors.healthy)
      : tone === 'bad'
        ? readableStatus(theme, colors.alert)
        : colors.textPrimary;
  const text = v === null || v === undefined || v === '' ? '—' : String(v);
  return (
    <View
      style={[
        styles.row,
        last ? null : { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.divider },
      ]}
      accessible
      accessibilityLabel={`${k}: ${text}`}
    >
      <Text style={[typography.body, { color: readableSecondary(theme) }]}>{k}</Text>
      <Text
        style={[
          big ? typography.stat : typography.headline,
          { color, textAlign: 'right', flexShrink: 0, fontVariant: ['tabular-nums'] },
        ]}
      >
        {text}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { padding: 16, paddingBottom: 120, maxWidth: 760, width: '100%', alignSelf: 'center' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 12, paddingVertical: 10, minHeight: 44 },
  bar: { height: 8, overflow: 'hidden', marginTop: 4 },
  link: { textAlign: 'center', marginTop: 12, fontWeight: '600', minHeight: 44 },
});
