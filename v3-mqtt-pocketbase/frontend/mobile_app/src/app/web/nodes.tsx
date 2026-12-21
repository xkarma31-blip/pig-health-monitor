import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  ScrollView,
  TouchableOpacity,
  StyleSheet,
  ActivityIndicator,
} from 'react-native';
import { useRouter } from 'expo-router';
import { useTheme, readableStatus, type SchemeOverride } from '../../theme';
import { useAuth } from '../../hooks/useAuth';
import { subscribeSensors } from '../../utils/pocketbase-data';
import { telemetryTime } from '../../utils/telemetry-time';
import {
  deviceFreshness,
  freshnessLabel,
  formatFirmware,
  formatRssi,
  toDeviceFields,
} from '../../utils/device-record';
import { playSound } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';
import { APP_VERSION } from '../../constants/app-info';

import { ListGroup, EmptyState, SegmentedControl, ChevronRightIcon, SensorGridIcon, AlertIcon } from '../../components/primitives';
import { AuthBanner } from '../../components/shared/AuthBanner';

type NodeRow = {
  id: string;
  name: string;
  kind: 'thermal' | 'acoustic';
  firmware: string;
  rssi: string;
  /** Device-reported acquisition time in ms; NaN when unknown. */
  lastSeenMs: number;
};

const STALE_MS = 5 * 60 * 1000;
const AGE_TICK_MS = 30_000;

function toRow(sensor: Record<string, unknown>, index: number): NodeRow {
  const fields = toDeviceFields(sensor, `node-${index}`);
  const kind = String(sensor.type || '').toLowerCase() === 'acoustic' || /mic|acoustic/i.test(fields.name)
    ? 'acoustic'
    : 'thermal';
  return {
    id: fields.id,
    name: fields.name,
    kind,
    firmware: formatFirmware(fields.firmware),
    rssi: formatRssi(fields.rssiDbm),
    lastSeenMs: telemetryTime(fields.lastSeenRaw),
  };
}

export default function NodesScreen() {
  const { user } = useAuth();
  const router = useRouter();
  const theme = useTheme();
  const { colors, spacing, radius, typography, schemeOverride, setSchemeOverride } = theme;

  const [nodes, setNodes] = useState<NodeRow[]>([]);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [reloadKey, setReloadKey] = useState(0);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), AGE_TICK_MS);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    let alive = true;
    const unsub = subscribeSensors(
      (sensors) => {
        if (!alive) return;
        setNodes(sensors.map((s, i) => toRow(s as unknown as Record<string, unknown>, i)));
        setState('ready');
      },
      () => {
        if (alive) setState('error');
      },
    );
    return () => {
      alive = false;
      unsub();
    };
  }, [reloadKey]);

  const openLogin = () => {
    playSound('tap');
    haptic('light');
    router.push('/login');
  };

  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={{ padding: spacing.lg, paddingBottom: spacing.xxl + 60 }}>
      {!user && (
        <AuthBanner
          title="Not authenticated"
          message="Log in to view device details"
          buttonLabel="LOG IN"
          onPress={openLogin}
        />
      )}

      <Text style={[typography.h1, { color: colors.textPrimary }]}>Hardware Nodes</Text>
      <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: 4 }]}>
        Devices registered in PocketBase. Freshness uses each device's reported time.
      </Text>

      <View style={{ marginTop: spacing.xl }}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 8 }}>
          <Text style={[typography.caption, { color: colors.textSecondary }]}>Hardware nodes</Text>
          <Text style={[typography.bodySmall, { color: colors.textSecondary }]}>{nodes.length} registered</Text>
        </View>

        {state === 'loading' ? (
          <View style={{ paddingVertical: spacing.xl, alignItems: 'center' }}>
            <ActivityIndicator color={colors.accent} />
            <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: spacing.sm }]}>Loading nodes…</Text>
          </View>
        ) : state === 'error' ? (
          <ListGroup>
            <EmptyState
              icon={<AlertIcon size={24} color={colors.alert} />}
              title="Nodes unavailable"
              message="Could not read the devices collection. Check the connection and retry."
            />
            <View style={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.lg }}>
              <TouchableOpacity
                onPress={() => { setState('loading'); setReloadKey((k) => k + 1); }}
                style={[styles.retryBtn, { backgroundColor: colors.accent, borderRadius: radius.sm }]}
                accessibilityRole="button"
                accessibilityLabel="Retry loading nodes"
              >
                <Text style={[typography.body, { color: colors.onAccent, fontWeight: '700' }]}>Retry</Text>
              </TouchableOpacity>
            </View>
          </ListGroup>
        ) : nodes.length === 0 ? (
          <ListGroup>
            <EmptyState
              icon={<SensorGridIcon size={24} color={colors.accent} />}
              title="No hardware connected"
              message="Pair a thermal or acoustic sensor node to start collecting data."
            />
          </ListGroup>
        ) : (
          <ListGroup>
            {nodes.map((node) => {
              const freshness = deviceFreshness(node.lastSeenMs, now, STALE_MS);
              const label = freshnessLabel(freshness);
              const tone =
                freshness === 'recent'
                  ? readableStatus(theme, colors.healthy)
                  : freshness === 'stale'
                    ? readableStatus(theme, colors.watch)
                    : colors.textSecondary;
              return (
                <View key={node.id} style={{ padding: spacing.md }}>
                  <View style={{ flexDirection: 'row', alignItems: 'center' }}>
                    <View style={{ backgroundColor: colors.accentSoft, borderRadius: radius.sm, width: 44, height: 44, alignItems: 'center', justifyContent: 'center', marginRight: spacing.md }}>
                      <SensorGridIcon size={18} color={colors.accent} />
                    </View>
                    <View style={{ flex: 1 }}>
                      <Text style={[typography.h2, { color: colors.textPrimary }]}>{node.name}</Text>
                      <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: 2 }]}>
                        {node.kind === 'acoustic' ? 'Acoustic node' : 'Thermal node'} · {node.id}
                      </Text>
                    </View>
                  </View>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginTop: spacing.md }}>
                    <View>
                      <Text style={[typography.bodySmall, { color: colors.textSecondary }]}>Firmware</Text>
                      <Text style={[typography.body, { color: colors.textPrimary, marginTop: 2, fontWeight: '600' }]}>{node.firmware}</Text>
                    </View>
                    <View>
                      <Text style={[typography.bodySmall, { color: colors.textSecondary }]}>Signal</Text>
                      <Text style={[typography.body, { color: colors.textPrimary, marginTop: 2, fontWeight: '600' }]}>{node.rssi}</Text>
                    </View>
                    <View>
                      <Text style={[typography.bodySmall, { color: colors.textSecondary }]}>Status</Text>
                      <Text style={[typography.body, { color: tone, marginTop: 2, fontWeight: '600' }]}>{label}</Text>
                    </View>
                  </View>
                </View>
              );
            })}
          </ListGroup>
        )}
      </View>

      {/* Appearance */}
      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.caption, { color: colors.textSecondary, marginBottom: spacing.sm }]}>Appearance</Text>
        <SegmentedControl
          options={[
            { key: 'system', label: 'System' },
            { key: 'light', label: 'Light' },
            { key: 'dark', label: 'Dark' },
          ]}
          value={schemeOverride}
          onChange={(key) => {
            playSound('tap');
            haptic('light');
            setSchemeOverride(key as SchemeOverride);
          }}
        />
      </View>

      {/* Account */}
      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.caption, { color: colors.textSecondary, marginBottom: spacing.sm }]}>Account</Text>
        <ListGroup>
          <TouchableOpacity
            style={{ flexDirection: 'row', alignItems: 'center', padding: spacing.md, minHeight: 44 }}
            activeOpacity={0.7}
            onPress={openLogin}
            accessibilityLabel="Log in"
            accessibilityHint="Navigates to login screen"
            accessibilityRole="button"
          >
            <Text style={[typography.h2, { color: colors.textPrimary, flex: 1, fontSize: 15 }]}>
              {user ? `Signed in as ${user.email || user.displayName || 'admin'}` : 'Log in'}
            </Text>
            <ChevronRightIcon size={16} color={colors.textSecondary} />
          </TouchableOpacity>
        </ListGroup>
      </View>

      {/* About */}
      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.caption, { color: colors.textSecondary, marginBottom: spacing.sm }]}>About</Text>
        <Text style={[typography.bodySmall, { color: colors.textSecondary }]}>PigPulse · v{APP_VERSION}</Text>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  retryBtn: { minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 16 },
});
