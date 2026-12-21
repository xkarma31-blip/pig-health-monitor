import React, { memo, useEffect, useMemo, useRef, useState } from 'react';
import { Platform, ScrollView, Text, TextInput, TouchableOpacity, View, StyleSheet } from 'react-native';
import { useRouter } from 'expo-router';
import { useTheme, readableSecondary, readableStatus } from '../../theme';
import { useAuth } from '../../hooks/useAuth';
import { subscribeSensors } from '../../utils/pocketbase-data';
import { telemetryTime } from '../../utils/telemetry-time';
import { useBreakpoint } from '../../hooks/useBreakpoint';
import {
  getAccessReason,
  resolveSelectedSource,
  setAccessConfig,
} from '../../utils/pocketbase';
import type { AccessMode } from '../../utils/source-policy';
import {
  toDeviceFields,
  formatFirmware,
  formatRssi,
  formatPower,
  deviceFreshness,
  freshnessLabel,
} from '../../utils/device-record';
import {
  ActionButton,
  AlertIcon,
  ChevronRightIcon,
  EmptyState,
  IconChip,
  ListGroup,
  ScreenHeader,
  SegmentedControl,
  SensorGridIcon,
  Skeleton,
  useToast,
  FocusFade,
} from '../../components/primitives';
import { playSound, setSoundEnabled as applySoundPreference } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';
import { loadFarmerSetup, saveFarmerSetup } from '../../utils/setupStore';
import { APP_VERSION } from '../../constants/app-info';

type Node = {
  id: string;
  name: string;
  /** Formatted firmware, 'unknown' when the device did not report it. */
  firmware: string;
  /** Formatted RSSI, '—' when the device did not report it. */
  rssi: string;
  /** Device-reported power, '—' when the device did not report it. */
  power: string;
  /** Device-reported acquisition time in ms, null when unknown/invalid. */
  lastSeenMs: number | null;
};

type LoadState = 'loading' | 'ready' | 'error';

// Disclosed legacy display policy — NOT a new acceptance threshold: a node reads
// Active while its last report is under five minutes old; older reads read
// "Not recently seen" (never a definitive "Offline"). The timestamp itself is
// always the real device value; nothing here invents a time.
const STALE_MS = 5 * 60 * 1000;
// Age ticks locally so the freshness label stays truthful as time passes.
const AGE_TICK_MS = 30_000;

function toNode(raw: Record<string, unknown>, index: number): Node {
  const fields = toDeviceFields(raw, `node-${index}`);
  const ts = telemetryTime(fields.lastSeenRaw);
  return {
    id: fields.id,
    name: fields.name,
    firmware: formatFirmware(fields.firmware),
    rssi: formatRssi(fields.rssiDbm),
    power: formatPower(fields.power),
    lastSeenMs: Number.isFinite(ts) ? ts : null,
  };
}

function SettingsScreen() {
  const theme = useTheme();
  const { colors, spacing, radius, typography, schemeOverride, setSchemeOverride, mode } = theme;
  const router = useRouter();
  const { user, loading: authLoading, logout } = useAuth();
  const { showToast } = useToast();
  const tier = useBreakpoint();
  const [state, setState] = useState<LoadState>('loading');
  const [nodes, setNodes] = useState<Node[]>([]);
  const [reloadKey, setReloadKey] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const [soundEnabled, setSoundEnabled] = useState(false);
  const [accessMode, setAccessMode] = useState<AccessMode>('auto');
  const [remoteUrl, setRemoteUrl] = useState('');
  const [remoteTest, setRemoteTest] = useState<{
    state: 'idle' | 'testing' | 'ok' | 'fail';
    ms?: number;
    detail?: string;
  }>({ state: 'idle' });
  const navTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => {
    if (navTimer.current) clearTimeout(navTimer.current);
  }, []);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const setup = await loadFarmerSetup();
        if (!alive) return;
        setSoundEnabled(setup.soundEnabled === true);
        applySoundPreference(setup.soundEnabled === true);
        setAccessMode(setup.accessMode);
        setRemoteUrl(setup.remotePbUrl);
      } catch {
        if (alive) setSoundEnabled(false);
      }
    })();
    return () => { alive = false; };
  }, []);

  // Bounded cleanup timer: recompute node age locally without re-reading data.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), AGE_TICK_MS);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    // The initial state is already 'loading'; a manual refresh flips to it
    // from the button handler, so there is no setState in the effect body.
    // Honest states: a read failure shows an error + retry instead of an empty
    // or demo list; an empty result is a real "no nodes paired".
    const unsub = subscribeSensors(
      (sensors) => {
        setNodes(sensors.map((s, i) => toNode(s as unknown as Record<string, unknown>, i)));
        setState('ready');
      },
      () => setState('error'),
    );
    return unsub;
  }, [reloadKey]);

  const nodeColumns = tier === 'expanded' ? 2 : 1;

  const nodeRows = useMemo(() => {
    const rows: Node[][] = [];
    for (let i = 0; i < nodes.length; i += nodeColumns) {
      rows.push(nodes.slice(i, i + nodeColumns));
    }
    return rows;
  }, [nodes, nodeColumns]);

  const contentMax = tier === 'expanded' ? 960 : tier === 'medium' ? 720 : undefined;

  const source = resolveSelectedSource();
  const sourceLabel =
    source.kind === 'local' ? 'LOCAL · hotspot'
      : source.kind === 'lan' ? 'LAN · venue'
        : source.kind === 'remote' ? 'REMOTE · tunnel'
          : source.kind === 'offline' ? 'OFFLINE'
            : source.kind === 'web-same-origin' ? 'WEB · same origin'
              : String(source.kind).toUpperCase();
  const sourceTone =
    source.kind === 'local' ? { fg: colors.healthy }
      : source.kind === 'lan' ? { fg: colors.watch }
        : source.kind === 'remote' ? { fg: colors.accent }
          : source.kind === 'offline' ? { fg: colors.alert }
            : { fg: readableSecondary(theme) };
  const modeHelp =
    accessMode === 'auto'
      ? 'Probes hotspot → venue LAN → tunnel, then uses the fastest reachable. Stale data is labelled.'
      : accessMode === 'local'
        ? 'Uses the PigPulse hotspot / saved Pi address. Lowest latency; no internet needed.'
        : 'Uses the public tunnel to the same Pi. Higher latency; offline and stale states are labelled.';
  const remoteTestText =
    remoteTest.state === 'testing' ? 'Testing…'
      : remoteTest.state === 'ok' ? `Reachable · ${remoteTest.ms ?? '?'} ms`
        : remoteTest.state === 'fail' ? `Unreachable${remoteTest.detail ? ` · ${remoteTest.detail}` : ''}`
          : 'Not tested';

  const changeMode = async (mode: AccessMode) => {
    const previous = accessMode;
    setAccessMode(mode);
    try {
      const setup = await loadFarmerSetup();
      await saveFarmerSetup({ accessMode: mode });
      setAccessConfig(mode, setup.remotePbUrl, setup.lanPbUrl);
      showToast(mode === 'auto' ? 'Connection: Auto' : mode === 'local' ? 'Connection: Local' : 'Connection: Remote');
      // Remount the tabs so the data hooks re-probe and re-resolve with the new mode.
      if (navTimer.current) clearTimeout(navTimer.current);
      navTimer.current = setTimeout(() => router.replace('/tabs'), 600);
    } catch {
      // The mode was never persisted — do not keep showing it as selected.
      setAccessMode(previous);
      showToast('Could not save the connection mode');
    }
  };

  const testRemote = async () => {
    setRemoteTest({ state: 'testing' });
    try {
      const setup = await loadFarmerSetup();
      const base = (setup.remotePbUrl || '').replace(/\/+$/, '');
      if (!base) { setRemoteTest({ state: 'fail', detail: 'no remote URL saved' }); return; }
      const t0 = Date.now();
      const res = await fetch(`${base}/api/health`, {
        headers: { Accept: 'application/json' },
        signal: AbortSignal.timeout ? AbortSignal.timeout(6000) : undefined,
      });
      if (!res.ok) { setRemoteTest({ state: 'fail', detail: `HTTP ${res.status}` }); return; }
      const body = (await res.json()) as { code?: number };
      if (body && body.code === 200) {
        setRemoteTest({ state: 'ok', ms: Date.now() - t0 });
      } else {
        setRemoteTest({ state: 'fail', detail: 'unexpected payload' });
      }
    } catch (e) {
      setRemoteTest({ state: 'fail', detail: e instanceof Error ? e.message : 'unreachable' });
    }
  };

  const saveRemoteUrl = async () => {
    const clean = remoteUrl.trim().replace(/\/+$/, '');
    if (clean && !/^https?:\/\//i.test(clean)) {
      showToast('Use http:// or https://');
      return;
    }
    try {
      const setup = await loadFarmerSetup();
      await saveFarmerSetup({ remotePbUrl: clean });
      setAccessConfig(accessMode, clean, setup.lanPbUrl);
      setRemoteTest({ state: 'idle' });
      showToast(clean ? 'Remote URL saved' : 'Remote URL cleared');
      if (navTimer.current) clearTimeout(navTimer.current);
      navTimer.current = setTimeout(() => router.replace('/tabs'), 500);
    } catch {
      showToast('Could not save the remote URL');
    }
  };

  return (
    <FocusFade>
    <ScrollView
      style={[styles.screen, { backgroundColor: colors.bg, flex: 1 }]}
      contentContainerStyle={[
        { padding: spacing.lg, paddingBottom: spacing.xxl * 2 + 66 },
        contentMax ? { width: '100%', maxWidth: contentMax, alignSelf: 'center' } : null,
      ]}
      showsVerticalScrollIndicator={false}
    >
      <ScreenHeader title="Settings" />

      {Platform.OS !== 'web' && (
        <View style={{ marginTop: spacing.xl }}>
          <View style={styles.sectionHead}>
            <Text accessibilityRole="header" style={[typography.sectionTitle, { color: colors.textPrimary }]}>Connection</Text>
            <Text style={[typography.bodySmall, { color: sourceTone.fg, fontSize: 14, fontWeight: '800' }]}>
              {sourceLabel}
            </Text>
          </View>
          <ListGroup>
            <View style={{ padding: spacing.md }}>
              <SegmentedControl
                options={[
                  { key: 'auto', label: 'Auto' },
                  { key: 'local', label: 'Local' },
                  { key: 'remote', label: 'Remote' },
                ]}
                value={accessMode}
                onChange={(k) => changeMode(k as AccessMode)}
              />
              <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: spacing.sm }]}>
                {modeHelp}
              </Text>
              <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 4 }]}>
                {getAccessReason()}
              </Text>
              <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: spacing.sm, flexWrap: 'wrap' }}>
                <ActionButton
                  variant="secondary"
                  onPress={testRemote}
                  disabled={remoteTest.state === 'testing'}
                  accessibilityLabel="Test remote connection"
                  accessibilityHint="Probes the saved public tunnel health endpoint"
                >
                  {remoteTest.state === 'testing' ? 'Testing…' : 'Test remote'}
                </ActionButton>
                <Text
                  style={[
                    typography.bodySmall,
                    {
                      marginLeft: spacing.sm,
                      color: remoteTest.state === 'ok'
                        ? colors.healthy
                        : remoteTest.state === 'fail'
                          ? colors.alert
                          : colors.textMuted,
                      fontSize: 16,
                    },
                  ]}
                >
                  {remoteTestText}
                </Text>
              </View>
              <Text style={[typography.headline, { color: colors.textPrimary, marginTop: spacing.lg }]}>
                Remote (public) PocketBase URL
              </Text>
              <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginBottom: 4, fontSize: 13 }]}>
                Use a public tunnel URL — not the Tailscale IP — if the phone has no Tailscale.
              </Text>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <TextInput
                  value={remoteUrl}
                  onChangeText={setRemoteUrl}
                  placeholder="https://your-public-pb-url"
                  placeholderTextColor={readableSecondary(theme)}
                  autoCapitalize="none"
                  autoCorrect={false}
                  keyboardType="url"
                  accessibilityLabel="Remote PocketBase URL"
                  style={[styles.urlInput, { borderColor: colors.divider, color: colors.textPrimary, backgroundColor: colors.surface }]}
                />
                <ActionButton
                  variant="secondary"
                  onPress={saveRemoteUrl}
                  accessibilityLabel="Save remote URL"
                  accessibilityHint="Stores the public PocketBase URL"
                >
                  Save
                </ActionButton>
              </View>
            </View>
          </ListGroup>
        </View>
      )}

      {/* Hardware nodes */}
      <View style={{ marginTop: spacing.xl }}>
        <View style={styles.sectionHead}>
          <Text accessibilityRole="header" style={[typography.sectionTitle, { color: colors.textPrimary }]}>Hardware nodes</Text>
          <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16 }]}>
            {state === 'ready' ? `${nodes.length} ${nodes.length === 1 ? 'node' : 'nodes'}` : '—'}
          </Text>
        </View>
        {state === 'loading' ? (
          <Skeleton rows={2} />
        ) : state === 'error' ? (
          <ListGroup>
            <EmptyState
              icon={<AlertIcon size={18} color={colors.alert} />}
              title="Couldn't load nodes"
              message="Something went wrong reaching the data source. Check the connection and try again."
            />
            <View style={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.lg }}>
              <ActionButton
                variant="secondary"
                onPress={() => { setState('loading'); setReloadKey((k) => k + 1); }}
                accessibilityLabel="Retry loading nodes"
                accessibilityHint="Reloads the hardware nodes list"
              >
                Retry
              </ActionButton>
            </View>
          </ListGroup>
        ) : nodes.length === 0 ? (
          <ListGroup>
            <EmptyState
              icon={<SensorGridIcon size={16} color={colors.accent} />}
              title="No nodes reported"
              message="The data source returned no sensor nodes. They will appear here when a device next reports."
            />
          </ListGroup>
        ) : (
          <View>
            {nodeRows.map((row, rowIdx) => (
              <View key={`node-row-${rowIdx}`} style={nodeColumns > 1 ? styles.gridRow : null}>
                {row.map((node) => {
                  const freshness = deviceFreshness(node.lastSeenMs, now, STALE_MS);
                  // Unknown time is neutral, not a red alarm: absence of a reading
                  // is not proof the hardware is down. 'stale' is a softer amber.
                  const freshnessTone =
                    freshness === 'recent'
                      ? { fg: colors.healthy, soft: colors.healthySoft }
                      : freshness === 'stale'
                        ? { fg: colors.watch, soft: colors.watchSoft }
                        : { fg: readableSecondary(theme), soft: colors.surfaceAlt };
                  return (
                    <View
                      key={node.id}
                      style={[{ marginBottom: spacing.md }, nodeColumns > 1 ? { flex: 1, paddingHorizontal: spacing.sm / 2 } : null]}
                    >
                      <ListGroup>
                        <View style={{ padding: spacing.md }}>
                          <View style={styles.nodeTop}>
                            <IconChip background={freshnessTone.soft}>
                              <SensorGridIcon size={16} color={freshnessTone.fg} />
                            </IconChip>
                            <Text style={[typography.h2, { color: colors.textPrimary, marginLeft: spacing.md, flex: 1 }]} numberOfLines={1}>
                              {node.name}
                            </Text>
                          </View>
                          <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 4, marginLeft: 50, fontSize: 16 }]}>
                            {node.firmware}
                          </Text>
                          <View style={[styles.nodeStats, { marginTop: spacing.md }]}>
                            <View>
                              <Text style={[typography.bodySmall, { color: readableSecondary(theme) }]}>Power</Text>
                              <Text style={[typography.headline, { color: colors.textPrimary, marginTop: 2 }]}>{node.power}</Text>
                            </View>
                            <View>
                              <Text style={[typography.bodySmall, { color: readableSecondary(theme) }]}>Signal</Text>
                              <Text style={[typography.headline, { color: colors.textPrimary, marginTop: 2 }]}>{node.rssi}</Text>
                            </View>
                            <View>
                              <Text style={[typography.bodySmall, { color: readableSecondary(theme) }]}>Status</Text>
                              <Text
                                style={[
                                  typography.headline,
                                  { color: freshness === 'recent' || freshness === 'stale' ? readableStatus(theme, freshnessTone.fg) : readableSecondary(theme), marginTop: 2 },
                                ]}
                              >
                                {freshnessLabel(freshness)}
                              </Text>
                            </View>
                          </View>
                        </View>
                      </ListGroup>
                    </View>
                  );
                })}
                {nodeColumns > 1 && row.length < nodeColumns ? (
                  <View style={{ flex: 1, paddingHorizontal: spacing.sm / 2 }} />
                ) : null}
              </View>
            ))}
          </View>
        )}
      </View>

      {/* Appearance */}
      <View style={{ marginTop: spacing.xl }}>
        <Text accessibilityRole="header" style={[typography.sectionTitle, { color: colors.textPrimary, marginBottom: spacing.md, paddingHorizontal: spacing.xs }]}>Appearance</Text>
        <SegmentedControl
          options={[
            { key: 'system', label: 'System' },
            { key: 'light', label: 'Light' },
            { key: 'dark', label: 'Dark' },
          ]}
          value={schemeOverride}
          onChange={setSchemeOverride}
        />
        <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16, marginTop: spacing.sm }]}>
          Saved on this device — currently following {schemeOverride === 'system' ? `system (${mode})` : `${mode} mode`}
        </Text>
      </View>

      {/* Sound feedback — silent by default, opt-in */}
      <View style={{ marginTop: spacing.xl }}>
        <Text accessibilityRole="header" style={[typography.sectionTitle, { color: colors.textPrimary, marginBottom: spacing.md, paddingHorizontal: spacing.xs }]}>Sound feedback</Text>
        <SegmentedControl
          options={[
            { key: 'off', label: 'Off' },
            { key: 'on', label: 'On' },
          ]}
          value={soundEnabled ? 'on' : 'off'}
          onChange={(key) => {
            const enabled = key === 'on';
            setSoundEnabled(enabled);
            applySoundPreference(enabled);
            void saveFarmerSetup({ soundEnabled: enabled }).catch(() => {
              showToast('Could not save sound setting');
            });
            if (enabled) playSound('tap');
          }}
        />
        <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16, marginTop: spacing.sm }]}>
          PigPulse is silent until you turn this on. Vibration and accessibility cues stay available.
        </Text>
      </View>

      {/* Account */}
      <View style={{ marginTop: spacing.xl }}>
        <Text accessibilityRole="header" style={[typography.sectionTitle, { color: colors.textPrimary, marginBottom: spacing.md, paddingHorizontal: spacing.xs }]}>Account</Text>
        <ListGroup>
          {authLoading ? (
            <View style={{ padding: spacing.md, minHeight: 44, justifyContent: 'center' }}>
              <Text style={[typography.body, { color: colors.textSecondary }]}>Checking session…</Text>
            </View>
          ) : user ? (
            <>
              <View style={[styles.row, { padding: spacing.md }]}>
                <View style={{ flex: 1 }}>
                  <Text style={[typography.h2, { color: colors.textPrimary, fontSize: 16 }]} numberOfLines={1}>
                    {user.email ?? user.displayName ?? 'Signed in'}
                  </Text>
                  <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 2, fontSize: 16 }]}>
                    Signed in on this device
                  </Text>
                </View>
              </View>
              <TouchableOpacity
                style={[styles.row, { padding: spacing.md, minHeight: 44 }]}
                activeOpacity={0.7}
                onPress={() => {
                  playSound('tap');
                  haptic('light');
                  logout()
                    .then(() => showToast('Signed out'))
                    .catch(() => showToast('Sign out failed'));
                }}
                accessibilityRole="button"
                accessibilityLabel="Sign out"
                accessibilityHint="Ends your session on this device"
              >
                <Text style={[typography.h2, { color: colors.alert, flex: 1, fontSize: 16 }]}>Sign out</Text>
                <ChevronRightIcon size={16} color={colors.textSecondary} />
              </TouchableOpacity>
            </>
          ) : (
            <TouchableOpacity
              style={[styles.row, { padding: spacing.md, borderRadius: radius.md, minHeight: 44 }]}
              activeOpacity={0.7}
              onPress={() => {
                playSound('tap');
                haptic('light');
                router.push('/login');
              }}
              accessibilityRole="button"
              accessibilityLabel="Log in"
              accessibilityHint="Opens the sign-in screen"
            >
              <View style={{ flex: 1 }}>
                <Text style={[typography.h2, { color: colors.textPrimary, flex: 0, fontSize: 16 }]}>Log in</Text>
                <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 2, fontSize: 16 }]}>
                  Sign in to view your events, roster, and sensor readings
                </Text>
              </View>
              <ChevronRightIcon size={16} color={colors.textSecondary} />
            </TouchableOpacity>
          )}
        </ListGroup>
      </View>

      {/* About */}
      <View style={{ marginTop: spacing.xl }}>
        <Text accessibilityRole="header" style={[typography.sectionTitle, { color: colors.textPrimary, marginBottom: spacing.md, paddingHorizontal: spacing.xs }]}>About</Text>
        <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16 }]}>Pigpulse · v{APP_VERSION}</Text>
      </View>
    </ScrollView>
    </FocusFade>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  sectionHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 8 },
  urlInput: { flex: 1, borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 10, fontSize: 16 },
  nodeTop: { flexDirection: 'row', alignItems: 'center' },
  nodeStats: { flexDirection: 'row', justifyContent: 'space-between' },
  row: { flexDirection: 'row', alignItems: 'center' },
  gridRow: { flexDirection: 'row', marginHorizontal: -6, marginBottom: 12 },
});

// Memoized: switching tabs rebuilds the navigator's screen elements, which would
// otherwise re-render every tab (including the ones you cannot see).
export default memo(SettingsScreen);
