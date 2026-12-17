import React, { ReactNode, useState } from 'react';
import { Animated, Platform, Pressable, StyleSheet, Text } from 'react-native';
import { useTheme } from '../../theme';

const useNativeDriver = Platform.OS !== 'web';

type ActionButtonVariant = 'primary' | 'secondary' | 'warning' | 'danger';

type ActionButtonProps = {
  children: ReactNode;
  onPress: () => void;
  variant?: ActionButtonVariant;
  accessibilityLabel?: string;
  accessibilityHint?: string;
  disabled?: boolean;
};

/**
 * Primary = filled brand green. Secondary / warning / danger are tinted
 * (soft fill, readable text) the way iOS "tinted" buttons are, so only one
 * action on a screen ever shouts.
 */
export function ActionButton({
  children,
  onPress,
  variant = 'primary',
  accessibilityLabel,
  accessibilityHint,
  disabled = false,
}: ActionButtonProps) {
  const { colors, spacing, typography, radius } = useTheme();
  const [scale] = useState(() => new Animated.Value(1));

  const palette = (() => {
    switch (variant) {
      case 'secondary':
        return { bg: colors.accentSoft, fg: colors.textPrimary };
      case 'warning':
        return { bg: colors.watchSoft, fg: colors.textPrimary };
      case 'danger':
        return { bg: colors.alertSoft, fg: colors.alert };
      default:
        return { bg: colors.accent, fg: colors.onAccent };
    }
  })();

  const spring = (to: number, speed: number) =>
    Animated.spring(scale, { toValue: to, useNativeDriver, speed, bounciness: 0 }).start();

  return (
    <Animated.View style={{ transform: [{ scale }], opacity: disabled ? 0.5 : 1 }}>
      <Pressable
        style={[
          styles.button,
          {
            backgroundColor: palette.bg,
            borderRadius: radius.md,
            borderCurve: 'continuous',
            paddingVertical: spacing.md,
            paddingHorizontal: spacing.xl,
            minHeight: 50,
            minWidth: 44,
          },
        ]}
        onPress={onPress}
        onPressIn={() => spring(0.97, 50)}
        onPressOut={() => spring(1, 24)}
        disabled={disabled}
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel ?? (typeof children === 'string' ? children : 'Action button')}
        accessibilityHint={accessibilityHint}
        accessibilityState={{ disabled }}
      >
        {typeof children === 'string' ? (
          <Text style={[typography.headline, { color: palette.fg }]}>{children}</Text>
        ) : (
          children
        )}
      </Pressable>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    flexDirection: 'row',
    gap: 8,
  },
});
