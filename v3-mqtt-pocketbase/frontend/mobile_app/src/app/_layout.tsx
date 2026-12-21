import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { StatusBar } from 'expo-status-bar';
import { Slot, usePathname } from 'expo-router';
import { View, TouchableOpacity, Platform } from 'react-native';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';
import { ThemeProvider, useTheme, elevation } from '../theme';
import { WebThemeProvider } from '../theme/WebThemeContext';
import { ToastProvider } from '../components/primitives/Toast';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { LoadingFallback } from '../components/FallbackComponent';
import { playSound, initSounds } from '../utils/sounds';
import { haptic, initHaptics } from '../utils/haptics';
import AdvisorModal from '../components/AdvisorModal';
import { SparkleIcon } from '../components/primitives/Icons';
import { AdvisorLauncherProvider } from '../components/AdvisorLauncher';
import { useWidgetSync } from '../hooks/useWidgetSync';
import { rootTopPadding } from '../utils/safe-area';

function RootInner({ children }: { children: React.ReactNode }) {
  const [advisorVisible, setAdvisorVisible] = useState(false);
  const [docked, setDocked] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const theme = useTheme();
  const { colors, mode } = theme;
  const insets = useSafeAreaInsets();
  const pathname = usePathname();
  const onWelcome = pathname === '/welcome' || pathname === '/app/welcome';
  const topInset = rootTopPadding(insets);

  // Keep the native Android widget cache in sync for the app's lifetime. Must be
  // called unconditionally (before the loading early return) inside ThemeProvider.
  useWidgetSync(mode, Platform.OS);

  useEffect(() => {
    let alive = true;
    const initializeApp = async () => {
      try {
        await initSounds();
        await initHaptics();
      } catch (error) {
        console.error('Failed to initialize app:', error);
      } finally {
        if (alive) setIsLoading(false);
      }
    };

    void initializeApp();
    return () => {
      alive = false;
    };
  }, []);

  const openAdvisor = useCallback(() => {
    playSound('toggle');
    haptic('light');
    setAdvisorVisible(true);
  }, []);

  const launcher = useMemo(() => ({ open: openAdvisor, setDocked }), [openAdvisor]);

  const closeAdvisor = () => {
    playSound('tap');
    haptic('light');
    setAdvisorVisible(false);
  };

  if (isLoading) {
    // Already inside the root ThemeProvider — no second provider here.
    return <LoadingFallback message="Initializing application..." />;
  }

  return (
    <View style={{ flex: 1, backgroundColor: colors.background, paddingTop: topInset }}>
      <StatusBar style={mode === 'dark' ? 'light' : 'dark'} />
      {/* Full-viewport shell — no desktop phone-card wrapper (matches deployed :8094) */}
      <AdvisorLauncherProvider value={launcher}>
        <View style={{ flex: 1, width: '100%' }}>
          {children}
        </View>
      </AdvisorLauncherProvider>
      {docked || onWelcome ? null : (
      <View
        pointerEvents="box-none"
        style={{ position: 'absolute', right: 16, bottom: insets.bottom + 96, zIndex: 999 }}
      >
        <TouchableOpacity
          style={{
            width: 52,
            height: 52,
            borderRadius: 26,
            backgroundColor: colors.accent,
            alignItems: 'center',
            justifyContent: 'center',
            ...elevation(theme, 3),
            borderWidth: 0,
          }}
          activeOpacity={0.85}
          onPress={openAdvisor}
          accessibilityLabel="Open advisor assistant"
          accessibilityHint="Opens the AI advisor chat"
          accessibilityRole="button"
        >
          <SparkleIcon size={24} color={colors.onAccent} />
        </TouchableOpacity>
      </View>
      )}
      <AdvisorModal visible={advisorVisible} onClose={closeAdvisor} />
    </View>
  );
}

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <WebThemeProvider>
        <ThemeProvider>
          <ToastProvider>
            <ErrorBoundary
              onError={(error, errorInfo) => {
                console.error('Root layout error:', error, errorInfo);
              }}
            >
              <RootInner>
                <Slot />
              </RootInner>
            </ErrorBoundary>
          </ToastProvider>
        </ThemeProvider>
      </WebThemeProvider>
    </SafeAreaProvider>
  );
}