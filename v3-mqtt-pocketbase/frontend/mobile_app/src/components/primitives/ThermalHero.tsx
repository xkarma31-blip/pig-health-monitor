import React, { memo, useEffect, useMemo, useRef, useState } from 'react';
import { Animated, Platform, Pressable, Text, View } from 'react-native';
import Svg, { Defs, LinearGradient, Rect, Stop } from 'react-native-svg';
import { useTheme, readableSecondary, withAlpha, elevation } from '../../theme';
import { ironRgb } from '../../utils/thermal-palette';
import { ThermometerIcon } from './Icons';
import { playSound } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';

const COLS = 32;
const ROWS = 24;
const useNativeDriver = Platform.OS !== 'web';

/** Placeholder tile in the no-image state. */
const ICON_BOX = 52;
/** Live / stale / offline dot. */
const STATUS_DOT = 7;

export type ThermalHeroState = 'live' | 'stale' | 'offline';

type ThermalHeroProps = {
  /** 768 temperature pixels (32×24) from a LIVE console frame — never simulated. */
  pixels?: number[] | null;
  min?: number;
  max?: number;
  state: ThermalHeroState;
  /** Scene-centre reading in °C (a barn scene, never an animal temperature). */
  temp: number | null;
  deviceLabel: string;
  /** Plain-language status line shown when there is no live image. */
  message: string;
  aspectRatio?: number;
  onPress: () => void;
};

function useHeatRgb(pixels: number[] | null | undefined, min?: number, max?: number) {
  return useMemo(() => {
    if (!pixels || pixels.length < COLS * ROWS) return null;
    const lo = typeof min === 'number' ? min : Math.min(...pixels);
    const hi = typeof max === 'number' ? max : Math.max(...pixels);
    const span = Math.max(0.25, hi - lo);
    const out = new Uint8ClampedArray(COLS * ROWS * 3);
    for (let i = 0; i < COLS * ROWS; i++) {
      const [r, g, b] = ironRgb((pixels[i] - lo) / span);
      out[i * 3] = r;
      out[i * 3 + 1] = g;
      out[i * 3 + 2] = b;
    }
    return out;
  }, [pixels, min, max]);
}

/** Web: a 32×24 canvas the browser scales up with smoothing (matches the Pi console). */
function HeatCanvas({ rgb }: { rgb: Uint8ClampedArray }) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;
    const img = ctx.createImageData(COLS, ROWS);
    for (let i = 0; i < COLS * ROWS; i++) {
      img.data[i * 4] = rgb[i * 3];
      img.data[i * 4 + 1] = rgb[i * 3 + 1];
      img.data[i * 4 + 2] = rgb[i * 3 + 2];
      img.data[i * 4 + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
  }, [rgb]);
  return React.createElement('canvas', {
    ref,
    width: COLS,
    height: ROWS,
    style: { width: '100%', height: '100%', objectFit: 'cover', display: 'block' },
  });
}

/** Native: the same grid as SVG cells, cropped to fill the tile. */
const HeatSvg = memo(function HeatSvg({ rgb }: { rgb: Uint8ClampedArray }) {
  const cells = useMemo(() => {
    const out: React.ReactNode[] = [];
    for (let y = 0; y < ROWS; y++) {
      for (let x = 0; x < COLS; x++) {
        const i = y * COLS + x;
        out.push(
          <Rect key={i} x={x} y={y} width={1.04} height={1.04} fill={`rgb(${rgb[i * 3]},${rgb[i * 3 + 1]},${rgb[i * 3 + 2]})`} />,
        );
      }
    }
    return out;
  }, [rgb]);
  return (
    <Svg width="100%" height="100%" viewBox={`0 0 ${COLS} ${ROWS}`} preserveAspectRatio="xMidYMid slice">
      {cells}
    </Svg>
  );
});

/**
 * The Home hero: the barn's live thermal scene, full width, with the scene
 * reading set large over a soft scrim. With no live frame it becomes a calm,
 * honest placeholder — it never fabricates an image.
 */
function ThermalHeroImpl({
  pixels,
  min,
  max,
  state,
  temp,
  deviceLabel,
  message,
  aspectRatio = 1.45,
  onPress,
}: ThermalHeroProps) {
  const theme = useTheme();
  const { colors, radius, spacing, typography } = theme;
  const rgb = useHeatRgb(state === 'live' ? pixels : null, min, max);
  const [scale] = useState(() => new Animated.Value(1));
  const spring = (to: number, speed: number) =>
    Animated.spring(scale, { toValue: to, useNativeDriver, speed, bounciness: 0 }).start();

  const chipFill = withAlpha(colors.shadow, 0.55);
  const stateLabel = state === 'live' ? 'Live' : state === 'stale' ? 'Stale' : 'Offline';
  const hasImage = rgb !== null;
  const tempValue = typeof temp === 'number' ? temp.toFixed(1) : '—';
  const tempText = typeof temp === 'number' ? `${temp.toFixed(1)}°` : '—';
  // Over imagery the text sits on a dark scrim, so it is white; on the
  // placeholder it sits on the quiet surface, so it follows the theme.
  const onImage = hasImage ? colors.white : colors.textPrimary;
  const onImageSoft = hasImage ? withAlpha(colors.white, 0.86) : readableSecondary(theme);

  return (
    <Animated.View
      style={{
        transform: [{ scale }],
        borderRadius: radius.xl,
        borderCurve: 'continuous',
        backgroundColor: hasImage ? colors.shadow : colors.badgeBg,
        ...elevation(theme, 2),
      }}
    >
      <Pressable
        onPress={() => {
          playSound('tap');
          haptic('light');
          onPress();
        }}
        onPressIn={() => spring(0.985, 50)}
        onPressOut={() => spring(1, 24)}
        accessibilityRole="button"
        accessibilityLabel={`Thermal view, ${stateLabel.toLowerCase()}. Scene temperature ${tempText.replace('°', ' degrees')}`}
        accessibilityHint="Opens the thermal camera preview"
        style={{
          aspectRatio,
          width: '100%',
          borderRadius: radius.xl,
          borderCurve: 'continuous',
          overflow: 'hidden',
          backgroundColor: hasImage ? colors.shadow : colors.badgeBg,
        }}
      >
        {hasImage ? (
          <View style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0 }}>
            {Platform.OS === 'web' ? <HeatCanvas rgb={rgb} /> : <HeatSvg rgb={rgb} />}
          </View>
        ) : (
          <View
            style={{
              flex: 1,
              alignItems: 'center',
              justifyContent: 'center',
              paddingHorizontal: spacing.xl,
              // Reserve the bottom overlay's band (hero value + device label),
              // otherwise the centered placeholder text collides with it on
              // short phone-width tiles.
              paddingBottom: 84,
            }}
          >
            <View
              style={{
                width: ICON_BOX,
                height: ICON_BOX,
                borderRadius: radius.md,
                borderCurve: 'continuous',
                backgroundColor: colors.surface,
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <ThermometerIcon size={24} color={colors.textSecondary} />
            </View>
            <Text style={[typography.headline, { color: colors.textPrimary, marginTop: spacing.md, textAlign: 'center' }]}>
              {state === 'stale' ? 'Last image is out of date' : 'No live thermal image'}
            </Text>
            <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: spacing.xs, textAlign: 'center' }]}>
              {message}
            </Text>
          </View>
        )}

        {hasImage ? (
          <Svg
            pointerEvents="none"
            width="100%"
            height="100%"
            style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0 }}
          >
            <Defs>
              <LinearGradient id="scrim" x1="0" y1="0" x2="0" y2="1">
                <Stop offset="0" stopColor={colors.shadow} stopOpacity={0.28} />
                <Stop offset="0.3" stopColor={colors.shadow} stopOpacity={0} />
                <Stop offset="0.52" stopColor={colors.shadow} stopOpacity={0} />
                <Stop offset="1" stopColor={colors.shadow} stopOpacity={0.72} />
              </LinearGradient>
            </Defs>
            <Rect x="0" y="0" width="100%" height="100%" fill="url(#scrim)" />
          </Svg>
        ) : null}

        {/* Top row */}
        <View
          pointerEvents="none"
          style={{
            position: 'absolute',
            top: spacing.md,
            left: spacing.md,
            right: spacing.md,
            flexDirection: 'row',
            justifyContent: 'space-between',
          }}
        >
          <View
            style={{
              paddingVertical: spacing.xs + 2,
              paddingHorizontal: spacing.md,
              borderRadius: radius.pill,
              backgroundColor: hasImage ? chipFill : colors.surface,
            }}
          >
            <Text style={[typography.label, { color: hasImage ? colors.white : colors.textPrimary }]}>Barn thermal</Text>
          </View>
          <View
            style={{
              flexDirection: 'row',
              alignItems: 'center',
              paddingVertical: spacing.xs + 2,
              paddingHorizontal: spacing.md,
              borderRadius: radius.pill,
              backgroundColor: hasImage ? chipFill : colors.surface,
            }}
          >
            <View
              style={{
                width: STATUS_DOT,
                height: STATUS_DOT,
                borderRadius: radius.pill,
                marginRight: spacing.xs + 2,
                backgroundColor:
                  state === 'live' ? colors.healthy : state === 'stale' ? colors.watch : colors.textSecondary,
              }}
            />
            <Text style={[typography.label, { color: hasImage ? colors.white : colors.textPrimary }]}>{stateLabel}</Text>
          </View>
        </View>

        {/* Bottom: the one number that matters, and where it comes from */}
        <View
          pointerEvents="none"
          style={{
            position: 'absolute',
            left: spacing.lg,
            right: spacing.lg,
            bottom: spacing.lg - spacing.xs,
          }}
        >
          {hasImage || typeof temp === 'number' ? (
            <View style={{ flexDirection: 'row', alignItems: 'flex-start' }}>
              <Text
                style={[
                  typography.heroValue,
                  { color: onImage, fontVariant: ['tabular-nums'] },
                ]}
              >
                {tempValue}
              </Text>
              <Text
                style={[
                  typography.heroUnit,
                  { color: onImageSoft, marginTop: spacing.sm, marginLeft: spacing.xs / 2 },
                ]}
              >
                °C
              </Text>
            </View>
          ) : null}
          <Text style={[typography.bodySmall, { color: onImageSoft, marginTop: spacing.xs / 2 }]} numberOfLines={1}>
            {deviceLabel}
          </Text>
        </View>
      </Pressable>
    </Animated.View>
  );
}

export const ThermalHero = memo(ThermalHeroImpl);
