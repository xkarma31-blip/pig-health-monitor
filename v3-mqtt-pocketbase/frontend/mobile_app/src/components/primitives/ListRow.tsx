import React, { memo, useEffect, useState } from 'react';
import { Animated, Platform, Pressable, Text, View } from 'react-native';
import { useTheme, statusColor, readableSecondary, type Status } from '../../theme';
import { IconChip } from './IconChip';
import { Sparkline } from './Sparkline';
import { ThermometerIcon, ChevronRightIcon } from './Icons';
import { playSound } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';

const useNativeDriver = Platform.OS !== 'web';

type ListRowProps = {
  title: string;
  subtitle?: string;
  value?: string;
  /** Word shown under the value, e.g. "Normal" — colour never carries meaning alone. */
  statusLabel?: string;
  status?: Status;
  trend?: number[];
  index?: number;
  chevron?: boolean;
  onPress?: () => void;
};

function ListRowImpl({
  title,
  subtitle,
  value,
  statusLabel,
  status = 'neutral',
  trend,
  index = 0,
  chevron = false,
  onPress,
}: ListRowProps) {
  const theme = useTheme();
  const { colors, spacing, typography } = theme;
  const { fg, bg } = statusColor(colors, status);
  const valueColor = status === 'neutral' ? colors.textPrimary : fg;

  const [opacity] = useState(() => new Animated.Value(0));
  const [scale] = useState(() => new Animated.Value(1));

  useEffect(() => {
    Animated.timing(opacity, { toValue: 1, duration: 320, delay: index * 40, useNativeDriver }).start();
  }, [index, opacity]);

  const spring = (to: number, speed: number) =>
    Animated.spring(scale, { toValue: to, useNativeDriver, speed, bounciness: 0 }).start();

  const body = (
    <View
      style={{
        flexDirection: 'row',
        alignItems: 'center',
        paddingHorizontal: spacing.lg,
        paddingVertical: spacing.md + 2,
        minHeight: 64,
      }}
    >
      <IconChip background={bg}>
        <ThermometerIcon size={18} color={fg} />
      </IconChip>
      <View style={{ flex: 1, marginLeft: spacing.md, marginRight: spacing.md }}>
        <Text style={[typography.headline, { color: colors.textPrimary }]} numberOfLines={1}>
          {title}
        </Text>
        {subtitle ? (
          <Text
            style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 2, fontSize: 16, lineHeight: 22 }]}
            numberOfLines={2}
          >
            {subtitle}
          </Text>
        ) : null}
      </View>
      {trend && trend.length > 1 ? (
        <View style={{ marginRight: spacing.md }}>
          <Sparkline trend={trend} color={fg} />
        </View>
      ) : null}
      {value || statusLabel ? (
        <View style={{ alignItems: 'flex-end' }}>
          {value ? (
            <Text
              style={[
                typography.title,
                { color: valueColor, fontSize: 20, fontVariant: ['tabular-nums'] },
              ]}
            >
              {value}
            </Text>
          ) : null}
          {statusLabel ? (
            <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: 2 }}>
              <View
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: 3,
                  backgroundColor: status === 'neutral' ? colors.textSecondary : fg,
                  marginRight: spacing.xs + 1,
                }}
              />
              <Text style={[typography.label, { color: readableSecondary(theme), fontSize: 14 }]}>{statusLabel}</Text>
            </View>
          ) : null}
        </View>
      ) : null}
      {chevron ? (
        <View style={{ marginLeft: spacing.sm }}>
          <ChevronRightIcon size={16} color={colors.textSecondary} />
        </View>
      ) : null}
    </View>
  );

  const a11yLabel = [title, value, statusLabel].filter(Boolean).join(', ');

  return (
    <Animated.View style={{ opacity, transform: [{ scale }] }}>
      {onPress ? (
        <Pressable
          onPress={() => {
            playSound('tap');
            haptic('light');
            onPress();
          }}
          onPressIn={() => spring(0.985, 50)}
          onPressOut={() => spring(1, 24)}
          accessibilityRole="button"
          accessibilityLabel={a11yLabel}
          accessibilityHint={subtitle || ''}
        >
          {body}
        </Pressable>
      ) : (
        <View accessible accessibilityLabel={a11yLabel} accessibilityHint={subtitle || ''}>
          {body}
        </View>
      )}
    </Animated.View>
  );
}

function sameTrend(a?: number[], b?: number[]): boolean {
  if (a === b) return true;
  if (!a || !b || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

/** Re-renders only when what the row shows actually changes. */
export const ListRow = memo(
  ListRowImpl,
  (p, n) =>
    p.title === n.title &&
    p.subtitle === n.subtitle &&
    p.value === n.value &&
    p.statusLabel === n.statusLabel &&
    p.status === n.status &&
    p.index === n.index &&
    p.chevron === n.chevron &&
    p.onPress === n.onPress &&
    sameTrend(p.trend, n.trend),
);
