import { FocusFade } from '../../components/primitives/FocusFade';
import React, { memo, useCallback, useState } from 'react';
import { ActivityIndicator, Pressable, View, Text, ScrollView, StyleSheet } from 'react-native';
import { useIsFocused, useLocalSearchParams, useRouter } from 'expo-router';
import { useTheme, readableSecondary, readableStatus } from '../../theme';
import { SegmentedControl } from '../../components/primitives/SegmentedControl';
import { HistoryLiveView } from '../../components/HistoryLiveView';
import { EnvironmentalHistoryPanel } from '../../components/EnvironmentalHistoryPanel';
import { AlertFeedPanel } from '../../components/AlertFeedPanel';
import {
  HISTORY_SEGMENT_OPTIONS,
  parseHistorySection,
  type HistorySection,
} from '../../utils/history-navigation';
import { exportTelemetryCsv, shareData } from '../../utils/data-export';

/**
 * History tab.
 *
 * Hosts four sections behind `?section=history|live|alerts|prediction`. The old
 * Live screen moved in as the `live` section; its retired route redirects here.
 * The section is query-backed so a selection survives refresh and back/forward
 * on web and native.
 *
 * Integration status: History (environmental series), Live (thermal/mic) and
 * Alerts are wired to real data. Prediction is an explicit placeholder — no
 * forecast producer exists, and NOTHING here fabricates readings or forecasts.
 */
function HistoryScreen() {
  const { colors, spacing, typography, radius } = useTheme();
  const router = useRouter();
  const params = useLocalSearchParams<{ section?: string | string[] }>();
  const isFocused = useIsFocused();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const { section, source } = parseHistorySection(params.section);

  const select = (key: HistorySection) => {
    try {
      router.setParams({ section: key });
    } catch {
      /* setParams can fail before navigation mounts */
    }
  };

  const handleExportTelemetry = useCallback(async () => {
    setExporting(true);
    setExportError(null);
    try {
      const csv = await exportTelemetryCsv();
      const date = new Date().toISOString().slice(0, 10);
      await shareData('PigPulse Telemetry', csv, `pigpulse-telemetry-${date}.csv`);
    } catch {
      setExportError("Couldn't export telemetry. Check your connection and try again.");
    }
    setExporting(false);
  }, []);

  return (
    <View style={[styles.container, { backgroundColor: colors.bg }]}>
      <View style={[styles.header, { paddingHorizontal: spacing.lg, paddingTop: spacing.lg }]}>
        <View style={styles.headerRow}>
          <View style={{ flex: 1 }}>
            <Text style={[typography.h1, { color: colors.textPrimary }]}>History</Text>
            <Text style={[typography.bodySmall, { color: colors.textSecondary, marginTop: 4 }]}>
              Recorded trends, the live barn feed, alerts and environmental prediction.
            </Text>
          </View>
          {section === 'history' ? (
            <Pressable
              onPress={handleExportTelemetry}
              disabled={exporting}
              accessibilityRole="button"
              accessibilityLabel="Export telemetry as CSV"
              accessibilityHint="Downloads or shares all telemetry data as a CSV file"
              style={[
                styles.exportBtn,
                {
                  backgroundColor: colors.surfaceAlt,
                  borderRadius: radius.sm,
                  marginTop: 4,
                  opacity: exporting ? 0.6 : 1,
                },
              ]}
            >
              {exporting ? (
                <ActivityIndicator size="small" color={colors.accent} />
              ) : (
                <Text style={[typography.body, { color: colors.accent, fontSize: 16, fontWeight: '600' }]}>
                  CSV
                </Text>
              )}
            </Pressable>
          ) : null}
        </View>
        {exportError ? (
          <View
            accessibilityRole="alert"
            style={[
              styles.exportError,
              { backgroundColor: colors.alertSoft, borderRadius: radius.sm, marginTop: spacing.sm },
            ]}
          >
            <Text style={[typography.bodySmall, { color: colors.alert, flex: 1, fontSize: 16 }]}>
              {exportError}
            </Text>
            <Pressable
              onPress={handleExportTelemetry}
              accessibilityRole="button"
              accessibilityLabel="Retry telemetry export"
              style={styles.exportErrorBtn}
            >
              <Text style={[typography.body, { color: colors.alert, fontSize: 16, fontWeight: '700' }]}>
                Retry
              </Text>
            </Pressable>
          </View>
        ) : null}
        <View style={{ marginTop: spacing.md }}>
          <SegmentedControl<HistorySection>
            options={[...HISTORY_SEGMENT_OPTIONS]}
            value={section}
            onChange={select}
          />
        </View>
        {source === 'invalid' ? (
          <Text
            accessibilityRole="alert"
            style={[
              typography.bodySmall,
              {
                color: colors.watch,
                marginTop: spacing.sm,
                backgroundColor: colors.surface,
                borderRadius: radius.sm,
                paddingHorizontal: spacing.sm,
                paddingVertical: spacing.xs,
              },
            ]}
          >
            Unrecognized history section — showing History.
          </Text>
        ) : null}
      </View>

      {/*
        Live section: mount the real panel only while this section is active AND
        the tab itself is focused. The conditional render is what unmounts the
        hidden feed/readers on inner selection or on losing tab focus (expo
        headless Tabs keep inactive screens mounted, so gating has to live here).
      */}
      {section === 'live' ? (
        isFocused ? <HistoryLiveView /> : null
      ) : section === 'alerts' ? (
        // Alerts renders its own FlatList (no outer ScrollView — nesting a
        // VirtualizedList inside a plain ScrollView warns and breaks
        // virtualization). Same focus-gating rationale as the Live section.
        isFocused ? <AlertFeedPanel /> : null
      ) : (
        <ScrollView
          style={{ flex: 1 }}
          contentContainerStyle={{ padding: spacing.lg, paddingBottom: spacing.xxl + 72 }}
          showsVerticalScrollIndicator={false}
        >
          {section === 'history' ? (
            <EnvironmentalHistoryPanel />
          ) : (
            <PendingPanel
              title="Environmental prediction"
              intro="Ambient temperature and humidity forecast (target/units, horizon, source, input cutoff, coverage, model/baseline revision, uncertainty) is unavailable in this build. There is no forecast producer to call and none is assumed to exist."
              items={[
                'Unavailable: no validated producer-age (source age) contract',
                'Unavailable: no validated coverage / regular-sampling window',
                'Unavailable: no evaluated model',
                'Ambient sources are distinct and must not be combined:',
                's3-mic ambient (SHT air) vs pi-thermal ambient (instrument Ta)',
                'Readiness states (capability only): unsupported source · no history · partial history · stale/invalid input · no evaluated model · ready',
              ]}
              footer="No forecast numbers are shown — no evaluated model exists in this build."
            />
          )}
        </ScrollView>
      )}
    </View>
  );
}

type PendingPanelProps = {
  title: string;
  intro: string;
  items: string[];
  footer: string;
};

/** Honest placeholder for a section whose data contract is not wired yet. */
function PendingPanel({ title, intro, items, footer }: PendingPanelProps) {
  const theme = useTheme();
  const { colors, spacing, typography, radius } = theme;
  return (
    <FocusFade>
    <View
      style={{
        backgroundColor: colors.surface,
        borderColor: colors.divider,
        borderWidth: StyleSheet.hairlineWidth,
        borderRadius: radius.md,
        padding: spacing.lg,
      }}
    >
      <Text style={[typography.h2, { color: colors.textPrimary }]}>{title}</Text>
      <Text style={[typography.body, { color: colors.textSecondary, marginTop: spacing.sm }]}>{intro}</Text>
      <View style={{ marginTop: spacing.md, gap: spacing.xs }}>
        {items.map((item) => (
          <Text
            key={item}
            style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16, lineHeight: 22 }]}
          >
            • {item}
          </Text>
        ))}
      </View>
      <Text
        style={[
          typography.bodySmall,
          {
            color: readableStatus(theme, colors.watch),
            marginTop: spacing.md,
            fontWeight: '600',
            fontSize: 16,
          },
        ]}
      >
        {footer}
      </Text>
    </View>
    </FocusFade>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  header: { paddingBottom: 0 },
  headerRow: { flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between' },
  exportBtn: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    minHeight: 44,
    minWidth: 44,
    justifyContent: 'center',
    alignItems: 'center',
  },
  exportError: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 6,
    paddingLeft: 12,
  },
  exportErrorBtn: {
    minHeight: 44,
    minWidth: 44,
    paddingHorizontal: 12,
    justifyContent: 'center',
    alignItems: 'center',
  },
});

// Memoized: switching tabs rebuilds the navigator's screen elements, which would
// otherwise re-render every tab (including the ones you cannot see).
export default memo(HistoryScreen);
