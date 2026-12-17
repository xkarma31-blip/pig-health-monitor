import React, { useEffect, useState } from 'react';
import { Animated, Platform, View } from 'react-native';
import { useTheme, elevation } from '../../theme';

const useNativeDriver = Platform.OS !== 'web';

function Bar({ width, height = 12 }: { width: number | `${number}%`; height?: number }) {
  const { colors, radius } = useTheme();
  return <View style={{ width, height, borderRadius: radius.pill, backgroundColor: colors.divider }} />;
}

function SkeletonRow() {
  const theme = useTheme();
  const { colors, radius, spacing } = theme;
  const [opacity] = useState(() => new Animated.Value(0.55));

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 1, duration: 900, useNativeDriver }),
        Animated.timing(opacity, { toValue: 0.55, duration: 900, useNativeDriver }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [opacity]);

  return (
    <Animated.View
      style={{
        opacity,
        flexDirection: 'row',
        alignItems: 'center',
        height: 72,
        paddingHorizontal: spacing.lg,
        marginBottom: spacing.md,
        backgroundColor: colors.surface,
        borderRadius: radius.lg,
        borderCurve: 'continuous',
        ...elevation(theme, 1),
      }}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <View style={{ width: 38, height: 38, borderRadius: 11, backgroundColor: colors.divider }} />
      <View style={{ flex: 1, marginLeft: spacing.md, gap: spacing.sm }}>
        <Bar width="46%" height={14} />
        <Bar width="68%" />
      </View>
      <Bar width={44} height={18} />
    </Animated.View>
  );
}

type SkeletonProps = { rows?: number };

export function Skeleton({ rows = 4 }: SkeletonProps) {
  return (
    <View>
      {Array.from({ length: rows }).map((_, i) => (
        <SkeletonRow key={i} />
      ))}
    </View>
  );
}
