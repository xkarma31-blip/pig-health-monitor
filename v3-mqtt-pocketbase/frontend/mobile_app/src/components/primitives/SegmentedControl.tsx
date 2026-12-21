import React, { useEffect, useRef, useState } from 'react';
import { Animated, Platform, Pressable, Text, View, LayoutChangeEvent } from 'react-native';
import { useTheme, elevation, readableSecondary } from '../../theme';
import { playSound } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';

const useNativeDriver = Platform.OS !== 'web';

type Option<T extends string> = { key: T; label: string };

type SegmentedControlProps<T extends string> = {
  options: Option<T>[];
  value: T;
  onChange: (key: T) => void;
};

/**
 * iOS-style segmented control: quiet track, raised thumb that glides.
 * Segments are equal width, so the thumb only ever translates — which lets
 * the whole glide run on the UI thread instead of re-laying-out each frame.
 */
export function SegmentedControl<T extends string>({ options, value, onChange }: SegmentedControlProps<T>) {
  const theme = useTheme();
  const { colors, radius, spacing, typography, isDark } = theme;
  const [trackW, setTrackW] = useState(0);
  const [x] = useState(() => new Animated.Value(0));
  const placed = useRef(false);

  const pad = spacing.xs - 1;
  const count = Math.max(1, options.length);
  const thumbW = trackW > 0 ? (trackW - pad * 2) / count : 0;
  const index = Math.max(0, options.findIndex((o) => o.key === value));

  const onTrackLayout = (e: LayoutChangeEvent) => {
    const w = e.nativeEvent.layout.width;
    setTrackW((prev) => (prev === w ? prev : w));
  };

  useEffect(() => {
    if (thumbW === 0) return;
    const target = index * thumbW;
    if (!placed.current) {
      // First placement snaps; later changes glide.
      x.setValue(target);
      placed.current = true;
      return;
    }
    const anim = Animated.spring(x, { toValue: target, useNativeDriver, speed: 22, bounciness: 2 });
    anim.start();
    return () => anim.stop();
  }, [index, thumbW, x]);

  const select = (key: T) => {
    if (key === value) return;
    onChange(key);
    playSound('tap');
    haptic('light');
  };

  const track = isDark ? colors.backgroundVariant : colors.badgeBg;
  const thumb = isDark ? colors.surfaceAlt : colors.surface;

  return (
    <View
      accessibilityRole="tablist"
      onLayout={onTrackLayout}
      style={{
        flexDirection: 'row',
        backgroundColor: track,
        borderRadius: radius.md,
        borderCurve: 'continuous',
        padding: pad,
        position: 'relative',
      }}
    >
      {thumbW > 0 ? (
        <Animated.View
          pointerEvents="none"
          style={{
            position: 'absolute',
            top: pad,
            bottom: pad,
            left: pad,
            width: thumbW,
            backgroundColor: thumb,
            borderRadius: radius.md - pad,
            borderCurve: 'continuous',
            transform: [{ translateX: x }],
            ...elevation(theme, 1),
          }}
        />
      ) : null}
      {options.map((opt) => {
        const isActive = opt.key === value;
        return (
          <Pressable
            key={opt.key}
            style={{ flex: 1, alignItems: 'center', justifyContent: 'center', paddingVertical: spacing.sm, zIndex: 1, minHeight: 44 }}
            onPress={() => select(opt.key)}
            accessibilityLabel={opt.label}
            accessibilityHint={isActive ? 'Currently selected' : `Select ${opt.label}`}
            accessibilityRole="tab"
            accessibilityState={{ selected: isActive }}
          >
            <Text
              style={[
                typography.body,
                {
                  fontWeight: isActive ? '600' : '500',
                  color: isActive ? colors.textPrimary : readableSecondary(theme),
                  fontSize: 16,
                },
              ]}
              numberOfLines={1}
            >
              {opt.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}
