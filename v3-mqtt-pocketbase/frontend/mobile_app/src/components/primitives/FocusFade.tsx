import React, { ReactNode, useCallback, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, Platform } from 'react-native';
import { useFocusEffect } from 'expo-router';

const useNativeDriver = Platform.OS !== 'web';

// Respect the system "reduce motion" setting without re-reading it per screen.
let reduceMotion = false;
void AccessibilityInfo.isReduceMotionEnabled()
  .then((v) => {
    reduceMotion = v;
  })
  .catch(() => undefined);
AccessibilityInfo.addEventListener?.('reduceMotionChanged', (v: boolean) => {
  reduceMotion = v;
});

/**
 * Wraps a tab screen so it eases in (a short fade and a few pixels of lift)
 * each time it comes into focus. Runs on the UI thread, so it stays smooth
 * even while the screen behind it is busy.
 */
export function FocusFade({ children }: { children: ReactNode }) {
  const [t] = useState(() => new Animated.Value(1));

  useFocusEffect(
    useCallback(() => {
      if (reduceMotion) {
        t.setValue(1);
        return undefined;
      }
      t.setValue(0);
      const anim = Animated.timing(t, {
        toValue: 1,
        duration: 240,
        easing: Easing.out(Easing.cubic),
        useNativeDriver,
      });
      anim.start();
      return () => anim.stop();
    }, [t]),
  );

  return (
    <Animated.View
      style={{
        flex: 1,
        opacity: t,
        transform: [{ translateY: t.interpolate({ inputRange: [0, 1], outputRange: [8, 0] }) }],
      }}
    >
      {children}
    </Animated.View>
  );
}
