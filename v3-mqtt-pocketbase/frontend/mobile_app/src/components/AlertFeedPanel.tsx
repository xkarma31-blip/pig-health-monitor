/**
 * AlertFeedPanel — embedded alerts section for the History tab.
 *
 * A compact, read-only feed of the most recent alerts (severity badge, kind
 * icon, message, timestamp). Tapping a card opens the shared AlertDetail
 * modal (cause + capture frame + surrounding readings). Full management
 * (filters, pagination, acknowledge, export) lives in the Events tab.
 */

import React, { useEffect, useState } from 'react';
import { FlatList, Pressable, Text, View, StyleSheet } from 'react-native';
import { useTheme, statusColor, type Status } from '../theme';
import { subscribeAlerts } from '../utils/pocketbase-data';
import { telemetryTime } from '../utils/telemetry-time';
import { mapAlert, typeDisplay, type AlertItem, type AlertKind } from '../utils/alert-record';
import { AlertDetail } from './AlertDetail';
import { CCTV_ENABLED } from '../utils/feature-flags';
import {
  AlertIcon,
  Badge,
  EmptyState,
  InfoIcon,
  Skeleton,
  ThermometerIcon,
  WaveformIcon,
} from './primitives';

type FeedItem = AlertItem & {
  timestamp: string;
  raw: Record<string, unknown>;
};

type LoadState = 'loading' | 'ready' | 'error';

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

const FEED_LIMIT = 20;

export function AlertFeedPanel() {
  const { colors, spacing, radius, typography } = useTheme();
  const [state, setState] = useState<LoadState>('loading');
  const [items, setItems] = useState<FeedItem[]>([]);
  const [detail, setDetail] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    let mounted = true;
    const unsub = subscribeAlerts(
      (records) => {
        if (!mounted) return;
        setItems(
          records.slice(0, FEED_LIMIT).map((r, i) => ({
            ...mapAlert(String(r.id ?? i), r),
            timestamp: formatTimestamp(r.timestamp ?? r.ts ?? r.createdAt),
            raw: r,
          })),
        );
        setState('ready');
      },
      () => {
        if (!mounted) return;
        setState((s) => (s === 'ready' ? s : 'error'));
      },
    );
    return () => {
      mounted = false;
      unsub();
    };
  }, []);

  if (state === 'loading') {
    return <Skeleton rows={4} />;
  }

  if (state === 'error') {
    return (
      <View
        style={[
          styles.panel,
          { backgroundColor: colors.surface, borderRadius: radius.md, padding: spacing.lg },
        ]}
      >
        <EmptyState
          icon={<AlertIcon size={18} color={colors.alert} />}
          title="Couldn't load alerts"
          message="Check the connection — the Events tab has a retry button."
        />
      </View>
    );
  }

  if (items.length === 0) {
    return (
      <View
        style={[
          styles.panel,
          { backgroundColor: colors.surface, borderRadius: radius.md, padding: spacing.lg },
        ]}
      >
        <EmptyState
          icon={<ThermometerIcon size={18} color={colors.accent} />}
          title="No alerts yet"
          message="Alerts recorded by your devices will appear here."
        />
      </View>
    );
  }

  const glyphColor = (status: Status) => statusColor(colors, status).fg;

  return (
    <View style={{ flex: 1 }}>
      <FlatList
        data={items}
        keyExtractor={(item) => item.id}
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{ paddingBottom: spacing.lg }}
        renderItem={({ item }) => (
          <Pressable
            onPress={() => setDetail(item.raw)}
            accessibilityRole="button"
            accessibilityLabel={`Alert: ${item.message}`}
            accessibilityHint={CCTV_ENABLED ? 'Opens what happened, with the camera capture frame' : 'Opens what happened'}
          >
            <View
              style={[
                styles.card,
                {
                  backgroundColor: colors.surface,
                  borderRadius: radius.md,
                  padding: spacing.md,
                  marginBottom: spacing.sm,
                },
              ]}
            >
              <View style={styles.top}>
                <Badge
                  label={item.label}
                  status={item.status}
                  icon={kindGlyph(item.kind, glyphColor(item.status))}
                />
                {item.timestamp ? (
                  <Text
                    style={[
                      typography.bodySmall,
                      { color: colors.textMuted, fontSize: 16, marginLeft: spacing.xs },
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
                    color: colors.textPrimary,
                    marginTop: spacing.xs,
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
                  { color: colors.textSecondary, marginTop: 4, fontSize: 16 },
                ]}
              >
                {typeDisplay(item)}
              </Text>
            </View>
          </Pressable>
        )}
      />
      <AlertDetail alert={detail} visible={detail !== null} onClose={() => setDetail(null)} />
    </View>
  );
}

const styles = StyleSheet.create({
  panel: {},
  card: {},
  top: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
});