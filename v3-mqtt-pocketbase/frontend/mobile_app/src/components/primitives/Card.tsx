import React, { ReactNode, useState } from 'react';
import { Animated, Platform, Pressable, StyleProp, View, ViewStyle } from 'react-native';
import { useTheme, elevation, type ElevationLevel } from '../../theme';
import { playSound } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';

const useNativeDriver = Platform.OS !== 'web';

type CardProps = {
  children: ReactNode;
  /** When set, the card is a button and springs down under the finger. */
  onPress?: () => void;
  level?: ElevationLevel;
  /** Inner padding; pass false for edge-to-edge content such as imagery. */
  padded?: boolean;
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
  accessibilityHint?: string;
};

/**
 * The one surface the redesigned screens are built from: continuous-corner
 * squircle, soft layered shadow in light mode, hairline edge in dark mode.
 */
export function Card({
  children,
  onPress,
  level = 1,
  padded = true,
  style,
  accessibilityLabel,
  accessibilityHint,
}: CardProps) {
  const theme = useTheme();
  const { colors, radius, spacing } = theme;
  const [scale] = useState(() => new Animated.Value(1));

  const surface: ViewStyle = {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderCurve: 'continuous',
    padding: padded ? spacing.lg + spacing.xs : 0,
    ...elevation(theme, level),
  };

  if (!onPress) {
    return (
      <View
        style={[surface, style]}
        accessible={accessibilityLabel ? true : undefined}
        accessibilityLabel={accessibilityLabel}
      >
        {children}
      </View>
    );
  }

  const spring = (to: number, speed: number) =>
    Animated.spring(scale, { toValue: to, useNativeDriver, speed, bounciness: 0 }).start();

  return (
    <Animated.View style={{ transform: [{ scale }] }}>
      <Pressable
        onPress={() => {
          playSound('tap');
          haptic('light');
          onPress();
        }}
        onPressIn={() => spring(0.975, 50)}
        onPressOut={() => spring(1, 24)}
        style={[surface, style]}
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel}
        accessibilityHint={accessibilityHint}
      >
        {children}
      </Pressable>
    </Animated.View>
  );
}
