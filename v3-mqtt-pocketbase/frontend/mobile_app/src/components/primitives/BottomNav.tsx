import React, { useEffect, useState } from 'react';
import { Animated, Platform, Pressable, Text, View, StyleSheet } from 'react-native';
import { useTabTrigger } from 'expo-router/ui';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useTheme, elevation, glassFill, readableSecondary } from '../../theme';
import { HomeIcon, BellIcon, AnalyticsIcon, SettingsIcon, SparkleIcon } from './Icons';
import { useAdvisorDock } from '../AdvisorLauncher';
import { playSound } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';

// `live` and `roster` remain valid route keys (the retired Live route still
// exists as a redirect alias) even though the bar no longer shows them.
export type TabKey = 'home' | 'events' | 'history' | 'live' | 'roster' | 'settings';

/** Height of the floating bar; screens add this to their bottom padding. */
export const NAV_HEIGHT = 66;

const useNativeDriver = Platform.OS !== 'web';

type NavButtonProps = {
  name: TabKey;
  label: string;
  icon: (color: string) => React.ReactNode;
  badge?: number;
};

function NavButton({ name, label, icon, badge }: NavButtonProps) {
  const theme = useTheme();
  const { colors, radius, typography } = theme;
  const [scale] = useState(() => new Animated.Value(1));
  const [pill] = useState(() => new Animated.Value(0));
  const { triggerProps } = useTabTrigger({
    name,
    onPress: () => {
      haptic('light');
      playSound('tap');
    },
  });

  const active = triggerProps.isFocused;
  const handlePress = triggerProps.onPress ?? undefined;

  useEffect(() => {
    Animated.spring(pill, { toValue: active ? 1 : 0, useNativeDriver, speed: 18, bounciness: 3 }).start();
  }, [active, pill]);

  const iconColor = active ? colors.accent : readableSecondary(theme);
  const showBadge = name !== 'events' || !active ? (badge ?? 0) > 0 : false;

  return (
    <Pressable
      style={styles.tab}
      onPress={handlePress}
      onPressIn={() => Animated.spring(scale, { toValue: 0.92, useNativeDriver, speed: 50, bounciness: 0 }).start()}
      onPressOut={() => Animated.spring(scale, { toValue: 1, useNativeDriver, speed: 24, bounciness: 0 }).start()}
      accessibilityRole="tab"
      accessibilityState={{ selected: active }}
      accessibilityLabel={label}
    >
      <Animated.View style={[styles.tabInner, { transform: [{ scale }] }]}>
        <Animated.View
          pointerEvents="none"
          style={{
            position: 'absolute',
            top: 0,
            right: 0,
            bottom: 0,
            left: 0,
            borderRadius: radius.pill,
            backgroundColor: colors.accentSoft,
            opacity: pill,
            transform: [{ scale: pill.interpolate({ inputRange: [0, 1], outputRange: [0.85, 1] }) }],
          }}
        />
        <View>
          {icon(iconColor)}
          {showBadge ? (
            <View style={[styles.badge, { backgroundColor: colors.alert, borderColor: colors.surface }]}>
              <Text style={[styles.badgeText, { color: colors.white }]}>{badge}</Text>
            </View>
          ) : null}
        </View>
        <Text
          style={[
            typography.label,
            { color: active ? colors.textPrimary : readableSecondary(theme), marginTop: 3, fontWeight: active ? '700' : '600' },
          ]}
          numberOfLines={1}
        >
          {label}
        </Text>
      </Animated.View>
    </Pressable>
  );
}

type BottomNavProps = {
  unreadEvents?: number;
};

/**
 * Floating frosted tab bar: a capsule that hovers above the content, with the
 * active tab held in a soft green pill. On web the glass is a real backdrop
 * blur; on native it is a high-opacity translucent surface.
 */
export function BottomNav({ unreadEvents = 0 }: BottomNavProps) {
  const theme = useTheme();
  const { colors, radius, spacing } = theme;
  const insets = useSafeAreaInsets();
  const advisor = useAdvisorDock();
  const [scale] = useState(() => new Animated.Value(1));

  const glass: Record<string, unknown> =
    Platform.OS === 'web'
      ? { backdropFilter: 'blur(22px) saturate(1.7)', WebkitBackdropFilter: 'blur(22px) saturate(1.7)' }
      : {};
  const material = {
    backgroundColor: glassFill(theme, Platform.OS === 'web' ? 0.82 : 0.95),
    ...elevation(theme, 3),
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.divider,
  };

  return (
    <View
      pointerEvents="box-none"
      style={{
        flexDirection: 'row',
        alignItems: 'center',
        paddingHorizontal: spacing.lg,
        paddingBottom: Math.max(insets.bottom, spacing.sm) + spacing.xs,
      }}
    >
      <View
        accessibilityRole="tablist"
        style={[
          styles.bar,
          { height: NAV_HEIGHT, borderRadius: radius.pill, padding: spacing.xs, flex: 1 },
          material,
          glass,
        ]}
      >
        <NavButton name="home" label="Home" icon={(c) => <HomeIcon size={22} color={c} />} />
        <NavButton name="events" label="Alerts" icon={(c) => <BellIcon size={22} color={c} />} badge={unreadEvents} />
        <NavButton name="history" label="History" icon={(c) => <AnalyticsIcon size={22} color={c} />} />
        <NavButton name="settings" label="Settings" icon={(c) => <SettingsIcon size={22} color={c} />} />
      </View>
      {advisor ? (
        <Animated.View style={{ marginLeft: spacing.sm, transform: [{ scale }] }}>
          <Pressable
            onPress={advisor.open}
            onPressIn={() => Animated.spring(scale, { toValue: 0.92, useNativeDriver, speed: 50, bounciness: 0 }).start()}
            onPressOut={() => Animated.spring(scale, { toValue: 1, useNativeDriver, speed: 24, bounciness: 0 }).start()}
            accessibilityRole="button"
            accessibilityLabel="Open advisor assistant"
            accessibilityHint="Opens the AI advisor chat"
            style={[
              {
                width: NAV_HEIGHT,
                height: NAV_HEIGHT,
                borderRadius: radius.pill,
                alignItems: 'center',
                justifyContent: 'center',
              },
              material,
              glass,
            ]}
          >
            <SparkleIcon size={26} color={colors.accent} />
          </Pressable>
        </Animated.View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'stretch' },
  tab: { flex: 1, alignItems: 'stretch', justifyContent: 'center', minHeight: 44 },
  tabInner: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  badge: {
    position: 'absolute',
    top: -5,
    right: -9,
    minWidth: 16,
    height: 16,
    borderRadius: 8,
    borderWidth: 1.5,
    paddingHorizontal: 3,
    alignItems: 'center',
    justifyContent: 'center',
  },
  badgeText: { fontSize: 10, fontWeight: '700' },
});
