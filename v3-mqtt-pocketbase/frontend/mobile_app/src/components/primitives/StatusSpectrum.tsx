import React, { memo } from 'react';
import { Text, View } from 'react-native';
import { useTheme, statusColor, readableSecondary, type Status } from '../../theme';

export type SpectrumItem = { key: string; label: string; count: number; status: Status };

type StatusSpectrumProps = { items: SpectrumItem[] };

/**
 * Proportional bar of device counts by their OWN reported status, with a
 * text legend so meaning never depends on colour alone. Counts only — it is
 * never a herd-health score.
 */
function StatusSpectrumImpl({ items }: StatusSpectrumProps) {
  const theme = useTheme();
  const { colors, radius, spacing, typography } = theme;
  const total = items.reduce((n, i) => n + i.count, 0);
  const visible = items.filter((i) => i.count > 0);
  const summary = items.map((i) => `${i.count} ${i.label}`).join(', ');

  return (
    <View accessible accessibilityLabel={`Reported status: ${summary}`}>
      <View
        style={{
          flexDirection: 'row',
          height: 10,
          borderRadius: radius.pill,
          overflow: 'hidden',
          backgroundColor: colors.divider,
          gap: 3,
        }}
      >
        {total > 0
          ? visible.map((i) => (
              <View
                key={i.key}
                style={{
                  flex: i.count,
                  backgroundColor:
                    i.status === 'neutral' ? colors.textSecondary : statusColor(colors, i.status).fg,
                  borderRadius: radius.pill,
                }}
              />
            ))
          : null}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginTop: spacing.md, columnGap: spacing.lg, rowGap: spacing.xs }}>
        {items.map((i) => (
          <View key={i.key} style={{ flexDirection: 'row', alignItems: 'center' }}>
            <View
              style={{
                width: 8,
                height: 8,
                borderRadius: radius.pill,
                marginRight: spacing.xs + 2,
                backgroundColor:
                  i.status === 'neutral' ? colors.textSecondary : statusColor(colors, i.status).fg,
              }}
            />
            <Text style={[typography.bodySmall, { color: readableSecondary(theme) }]}>
              <Text style={{ color: colors.textPrimary, fontWeight: '600' }}>{i.count}</Text> {i.label}
            </Text>
          </View>
        ))}
      </View>
    </View>
  );
}

export const StatusSpectrum = memo(StatusSpectrumImpl);
