import React, { useCallback, useEffect, useState } from 'react';
import {
  View,
  Text,
  ScrollView,
  StyleSheet,
  TouchableOpacity,
  RefreshControl,
  ActivityIndicator,
} from 'react-native';
import { useLocalSearchParams } from 'expo-router';
import { useTheme, readableStatus } from '../../theme';
import { pbList } from '../../utils/pocketbase';
import { AlertIcon, EmptyState, ListGroup, PigPlusIcon } from '../../components/primitives';

type PigRow = {
  id: string;
  name: string;
  status: 'healthy' | 'watch' | 'alert';
  healthLabel: string;
  breed: string;
  pen: string;
  updated: string;
};

function mapPig(rec: Record<string, unknown>): PigRow {
  const tags = (rec.tags && typeof rec.tags === 'object' ? rec.tags : {}) as Record<string, unknown>;
  const raw = String(rec.healthStatus || 'NORMAL').toUpperCase();
  const status: PigRow['status'] =
    raw === 'CRITICAL' || raw === 'ALERT' || raw === 'FEVER' || raw === 'HIGH'
      ? 'alert'
      : raw === 'ELEVATED' || raw === 'WATCH' || raw === 'WARNING'
        ? 'watch'
        : 'healthy';
  const updatedRaw = rec.updated || rec.created;
  const updated = updatedRaw ? new Date(String(updatedRaw)) : null;
  return {
    id: String(rec.pigId || rec.id || ''),
    name: String(rec.name || 'Unnamed pig'),
    status,
    healthLabel: raw,
    breed: tags.breed != null ? String(tags.breed) : '—',
    pen: tags.pen != null ? String(tags.pen) : '—',
    updated: updated && !Number.isNaN(updated.getTime()) ? updated.toLocaleString() : '—',
  };
}

export default function PigsScreen() {
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;
  const params = useLocalSearchParams<{ pig?: string }>();
  const selectedId = typeof params.pig === 'string' ? params.pig : '';

  const [pigs, setPigs] = useState<PigRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  const load = useCallback(async () => {
    try {
      const { items } = await pbList('pigs', { sort: '-created', perPage: 200 });
      setPigs(items.map((r) => mapPig(r as Record<string, unknown>)));
      setError(null);
    } catch {
      setError('Could not load the pig roster. Check the connection and try again.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const { items } = await pbList('pigs', { sort: '-created', perPage: 200 });
        if (cancelled) return;
        setPigs(items.map((r) => mapPig(r as Record<string, unknown>)));
        setError(null);
      } catch {
        if (!cancelled) {
          setError('Could not load the pig roster. Check the connection and try again.');
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const onRefresh = useCallback(() => {
    setRefreshing(true);
    void load();
  }, [load]);

  const toneFor = (status: PigRow['status']) =>
    status === 'alert'
      ? readableStatus(theme, colors.alert)
      : status === 'watch'
        ? readableStatus(theme, colors.watch)
        : readableStatus(theme, colors.healthy);

  const counts = {
    healthy: pigs.filter((p) => p.status === 'healthy').length,
    watch: pigs.filter((p) => p.status === 'watch').length,
    alert: pigs.filter((p) => p.status === 'alert').length,
  };

  return (
    <ScrollView
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={{ padding: spacing.lg, paddingBottom: spacing.xxl + 60 }}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={onRefresh} colors={[colors.accent]} tintColor={colors.accent} />
      }
    >
      <Text style={[typography.h1, { color: colors.textPrimary }]}>Pig Roster</Text>
      <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: 4 }]}>
        Live roster from PocketBase. Temperatures are whole-pen readings, not per-pig measurements.
      </Text>

      <View style={styles.statsRow}>
        {[
          { label: 'Healthy', value: counts.healthy, color: readableStatus(theme, colors.healthy) },
          { label: 'Watch', value: counts.watch, color: readableStatus(theme, colors.watch) },
          { label: 'Alert', value: counts.alert, color: readableStatus(theme, colors.alert) },
          { label: 'Total', value: pigs.length, color: colors.textPrimary },
        ].map((s) => (
          <View key={s.label} style={{ alignItems: 'center', flex: 1 }}>
            <Text style={[typography.h2, { color: s.color }]}>{s.value}</Text>
            <Text style={[typography.bodySmall, { color: colors.textSecondary }]}>{s.label}</Text>
          </View>
        ))}
      </View>

      {loading ? (
        <View style={{ paddingVertical: spacing.xl, alignItems: 'center' }}>
          <ActivityIndicator color={colors.accent} />
          <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: spacing.sm }]}>
            Loading roster…
          </Text>
        </View>
      ) : error ? (
        <ListGroup>
          <EmptyState
            icon={<AlertIcon size={24} color={colors.alert} />}
            title="Roster unavailable"
            message={error}
          />
          <View style={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.lg }}>
            <TouchableOpacity
              onPress={() => { setLoading(true); setError(null); setReloadKey((k) => k + 1); }}
              style={[styles.retryBtn, { backgroundColor: colors.accent, borderRadius: radius.sm }]}
              accessibilityRole="button"
              accessibilityLabel="Retry loading roster"
            >
              <Text style={[typography.body, { color: colors.onAccent, fontWeight: '700' }]}>Retry</Text>
            </TouchableOpacity>
          </View>
        </ListGroup>
      ) : pigs.length === 0 ? (
        <ListGroup>
          <EmptyState
            icon={<PigPlusIcon size={24} color={colors.accent} />}
            title="No pigs enrolled"
            message="Enroll pigs from the mobile app's Roster tab to see them here."
          />
        </ListGroup>
      ) : (
        <ListGroup>
          {pigs.map((pig) => {
            const selected = selectedId !== '' && pig.id === selectedId;
            return (
              <View
                key={pig.id}
                style={[
                  styles.row,
                  {
                    borderLeftColor: selected ? colors.accent : 'transparent',
                    borderBottomColor: colors.divider,
                    backgroundColor: selected ? colors.accentSoft : 'transparent',
                  },
                ]}
              >
                <View style={{ flex: 1 }}>
                  <Text style={[typography.h2, { color: colors.textPrimary, fontSize: 16 }]}>{pig.name}</Text>
                  <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: 2 }]}>
                    {pig.id} · {pig.breed} · {pig.pen}
                  </Text>
                  <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: 2 }]}>
                    Updated {pig.updated}
                  </Text>
                </View>
                <Text style={[typography.bodySmall, { color: toneFor(pig.status), fontWeight: '700' }]}>
                  {pig.healthLabel}
                </Text>
              </View>
            );
          })}
        </ListGroup>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  statsRow: { flexDirection: 'row', marginTop: 20, marginBottom: 20 },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: 16,
    minHeight: 56,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderLeftWidth: 3,
  },
  retryBtn: { minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 16 },
});
