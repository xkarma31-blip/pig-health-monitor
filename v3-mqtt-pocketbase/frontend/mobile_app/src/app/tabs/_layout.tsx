import React, { useEffect, useState } from 'react';
import { View, Platform, StyleSheet } from 'react-native';
import { Tabs, TabSlot, TabList, TabTrigger } from 'expo-router/ui';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { BottomNav } from '../../components/primitives/BottomNav';
import { SidebarNav, SIDEBAR_WIDTH, SIDEBAR_RAIL_WIDTH } from '../../components/primitives/SidebarNav';
import { useBreakpoint } from '../../hooks/useBreakpoint';
import { useUnreadAlerts } from '../../hooks/useUnreadAlerts';

const SIDEBAR_KEY = 'pigpulse.sidebar.collapsed';

// Screens you have left are frozen (React stops re-rendering them), so a tab
// you are not looking at costs nothing. The upstream type insists on
// title/action, which only apply to triggers — hence the cast.
const TAB_SCREEN_OPTIONS = { freezeOnBlur: true } as never;

export default function TabLayout() {
  const tier = useBreakpoint();
  const expanded = tier === 'expanded';
  const [collapsed, setCollapsed] = useState(false);
  const unreadEvents = useUnreadAlerts();

  // Rehydrate the sidebar preference (localStorage on web, AsyncStorage on native).
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        let raw: string | null = null;
        if (Platform.OS === 'web' && typeof localStorage !== 'undefined') {
          raw = localStorage.getItem(SIDEBAR_KEY);
        } else {
          raw = await AsyncStorage.getItem(SIDEBAR_KEY);
        }
        if (alive && raw === '1') setCollapsed(true);
      } catch { /* preference is a nicety, never fatal */ }
    })();
    return () => { alive = false; };
  }, []);

  const toggleSidebar = () => {
    const next = !collapsed;
    setCollapsed(next);
    // Persist outside the state updater: updaters must stay pure (React may
    // invoke them more than once), and a failed write is never fatal.
    try {
      if (Platform.OS === 'web' && typeof localStorage !== 'undefined') {
        localStorage.setItem(SIDEBAR_KEY, next ? '1' : '0');
      } else {
        void AsyncStorage.setItem(SIDEBAR_KEY, next ? '1' : '0').catch(() => {});
      }
    } catch { /* ignore storage failures */ }
  };

  const railWidth = collapsed ? SIDEBAR_RAIL_WIDTH : SIDEBAR_WIDTH;

  return (
    <Tabs options={{ screenOptions: TAB_SCREEN_OPTIONS }}>
      {expanded ? (
        <View style={styles.expandedRow}>
          <SidebarNav collapsed={collapsed} onToggle={toggleSidebar} unreadEvents={unreadEvents} />
          {/* Absolute insets give the slot a definite height in every engine
              (Firefox resolves % heights against flex-grown boxes as auto,
              which used to push the nav below the fold). flexShrink:1 keeps
              the inner ScreenContainer bounded so ScrollViews can scroll. */}
          <View style={[styles.slotArea, { left: railWidth }]}>
            <TabSlot style={styles.slotScroll} />
          </View>
        </View>
      ) : (
        <>
          <View style={styles.slotArea}>
            <TabSlot style={styles.slotScroll} />
          </View>
          <View style={styles.navArea}>
            <BottomNav unreadEvents={unreadEvents} />
          </View>
        </>
      )}
      {/* Defines the tab routes; the visible bars live above. A route only
          exists if it has a trigger, so the retired `live` route keeps a
          (hidden) trigger even though its only job now is to redirect into
          the History tab's Live section. */}
      <TabList style={styles.hiddenTabList}>
        <TabTrigger name="home" href="/tabs" />
        <TabTrigger name="events" href="/tabs/events" />
        <TabTrigger name="history" href="/tabs/history" />
        <TabTrigger name="live" href="/tabs/live" />
        <TabTrigger name="roster" href="/tabs/roster" />
        <TabTrigger name="settings" href="/tabs/settings" />
      </TabList>
    </Tabs>
  );
}

const styles = StyleSheet.create({
  expandedRow: { flex: 1 },
  slotArea: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
  },
  // ScreenContainer ships flexShrink:0 (content-sized); allow it to shrink
  // to the definite slot height or ScrollViews grow to content and never scroll.
  slotScroll: { height: '100%', flexShrink: 1 },
  navArea: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    zIndex: 10,
    elevation: 10,
  },
  hiddenTabList: { display: 'none' },
});