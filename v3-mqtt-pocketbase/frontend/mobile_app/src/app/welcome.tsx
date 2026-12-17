/**
 * Opening page.
 *
 * Deliberately quiet: the logo (box + bold "Pigpulse") in the corner, a plain-spoken
 * headline, and the brand's own pulse line drawn once across the middle of
 * the page — the whole logo is the picture. No decoration around it.
 *
 * The mark's path is the supplied artwork, untouched; colours are the app's
 * own. The draw-on respects the system "reduce motion" setting.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
  AccessibilityInfo,
  Animated,
  Easing,
  Platform,
  Pressable,
  Text,
  View,
  type LayoutChangeEvent,
} from 'react-native';
import Svg, { ClipPath, Defs, G, Path, Rect } from 'react-native-svg';
import { useRouter } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useTheme, brand, readableSecondary } from '../theme';
import { BrandWordmark, ChevronRightIcon } from '../components/primitives';
import { MARK_BOUNDS, MARK_PATH } from '../components/brand/markPath';
import { loadFarmerSetup } from '../utils/setupStore';
import { markWelcomeSeen } from '../utils/welcomeStore';
import { welcomeDestination } from '../utils/welcomeFlow';
import { playSound } from '../utils/sounds';
import { haptic } from '../utils/haptics';

const useNativeDriver = Platform.OS !== 'web';

const DRAW_START = 500;
const DRAW_MS = 1900;
const CLOCK_END = DRAW_START + DRAW_MS;

const easeOut = (t: number) => Easing.out(Easing.cubic)(Math.min(1, Math.max(0, t)));

/** A short frame clock for the one-time draw-on. Stops by itself. */
function useClock(enabled: boolean): number {
  const [ms, setMs] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let raf = 0;
    const start = Date.now();
    const tick = () => {
      const e = Date.now() - start;
      if (e >= CLOCK_END) {
        setMs(CLOCK_END);
        return;
      }
      setMs(e);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [enabled]);
  return enabled ? ms : CLOCK_END;
}

export default function WelcomeScreen() {
  const theme = useTheme();
  const { colors, radius, spacing, typography, isDark } = theme;
  const router = useRouter();
  const insets = useSafeAreaInsets();

  const [reduceMotion, setReduceMotion] = useState(false);
  const [area, setArea] = useState({ w: 0, h: 0 });
  const ms = useClock(!reduceMotion);

  useEffect(() => {
    void AccessibilityInfo.isReduceMotionEnabled().then(setReduceMotion).catch(() => undefined);
  }, []);

  const [intro] = useState(() => new Animated.Value(0));
  useEffect(() => {
    Animated.timing(intro, {
      toValue: 1,
      duration: 650,
      delay: 120,
      easing: Easing.out(Easing.cubic),
      useNativeDriver,
    }).start();
  }, [intro]);

  const onAreaLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    setArea((a) => (a.w === width && a.h === height ? a : { w: width, h: height }));
  };

  // The mark runs in from just off the left edge and ends inside the right.
  const geo = useMemo(() => {
    const sc = (area.w * 0.98) / MARK_BOUNDS.width;
    const tx = -area.w * 0.03 - MARK_BOUNDS.x * sc;
    const ty = area.h * 0.5 - (MARK_BOUNDS.y + MARK_BOUNDS.height / 2) * sc;
    return { sc, tx, ty };
  }, [area.w, area.h]);

  const drawT = reduceMotion ? 1 : easeOut((ms - DRAW_START) / DRAW_MS);
  const revealW = drawT * 1100;

  const pageBg = isDark ? colors.bg : colors.accentSoft;

  const go = async (to: 'start' | 'login') => {
    playSound('tap');
    haptic('light');
    await markWelcomeSeen();
    if (to === 'login') {
      router.replace('/login');
      return;
    }
    const setup = await loadFarmerSetup().catch(() => null);
    router.replace(welcomeDestination(Boolean(setup && setup.setupDone)));
  };

  return (
    <View style={{ flex: 1, backgroundColor: pageBg, paddingHorizontal: spacing.xl }}>
      {/* The logo, small and alone — top left (the square tile is 28px tall) */}
      <View style={{ paddingTop: spacing.md + spacing.xs / 2, marginLeft: -spacing.xs / 2 }}>
        <BrandWordmark height={40} />
      </View>

      <Animated.View
        style={{
          marginTop: spacing.xxl,
          opacity: intro,
          transform: [{ translateY: intro.interpolate({ inputRange: [0, 1], outputRange: [10, 0] }) }],
        }}
      >
        <Text
          accessibilityRole="header"
          style={[typography.heroTitle, { color: colors.textPrimary }]}
        >
          Know how the{'\n'}barn is doing.
        </Text>
        <Text style={[typography.callout, { color: readableSecondary(theme), marginTop: spacing.md, maxWidth: 320 }]}>
          Live heat and sound from your barn, right on your phone.
        </Text>
      </Animated.View>

      {/* The picture is the logo itself: the pulse, drawn once, ending in the tail */}
      <View
        onLayout={onAreaLayout}
        style={{ flex: 1, marginHorizontal: -spacing.xl }}
        accessibilityRole="image"
        accessibilityLabel="The PigPulse mark: a heartbeat line that curls into a pig's tail"
      >
        {area.w > 0 ? (
          <Svg width={area.w} height={area.h}>
            <Defs>
              <ClipPath id="draw">
                <Rect x={0} y={0} width={Math.max(0.01, revealW)} height={1024} />
              </ClipPath>
            </Defs>
            <G transform={`translate(${geo.tx} ${geo.ty}) scale(${geo.sc})`}>
              <Path d={MARK_PATH} fill={brand.green} clipPath="url(#draw)" />
            </G>
          </Svg>
        ) : null}
      </View>

      <View style={{ paddingBottom: Math.max(insets.bottom, spacing.lg) + spacing.xs }}>
        <Pressable
          onPress={() => void go('start')}
          accessibilityRole="button"
          accessibilityLabel="Get started"
          accessibilityHint="Opens setup, or your dashboard if setup is done"
          style={({ pressed }) => ({
            minHeight: 58,
            borderRadius: radius.lg,
            borderCurve: 'continuous',
            backgroundColor: colors.textPrimary,
            flexDirection: 'row',
            alignItems: 'center',
            justifyContent: 'center',
            opacity: pressed ? 0.88 : 1,
            transform: [{ scale: pressed ? 0.985 : 1 }],
          })}
        >
          <Text style={[typography.buttonLabel, { color: colors.bg }]}>Get started</Text>
          <View style={{ marginLeft: spacing.sm }}>
            <ChevronRightIcon size={18} color={colors.bg} />
          </View>
        </Pressable>

        <Pressable
          onPress={() => void go('login')}
          accessibilityRole="button"
          accessibilityLabel="Sign in"
          style={{ minHeight: 48, alignItems: 'center', justifyContent: 'center', marginTop: spacing.xs }}
        >
          <Text style={[typography.body, { color: readableSecondary(theme) }]}>
            Already have an account? <Text style={{ color: colors.textPrimary, fontWeight: '700' }}>Sign in</Text>
          </Text>
        </Pressable>

        <Text style={[typography.footnote, { color: readableSecondary(theme), textAlign: 'center' }]}>
          Screening tool · not a clinical device
        </Text>
      </View>
    </View>
  );
}
