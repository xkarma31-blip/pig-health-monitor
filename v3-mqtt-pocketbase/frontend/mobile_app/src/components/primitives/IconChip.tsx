import React, { ReactNode } from 'react';
import { View } from 'react-native';

type IconChipProps = {
  background: string;
  size?: number;
  children: ReactNode;
};

/** Squircle icon tile (continuous corners, ~30% radius) like an app icon. */
export function IconChip({ background, size = 38, children }: IconChipProps) {
  return (
    <View
      style={{
        width: size,
        height: size,
        borderRadius: Math.round(size * 0.3),
        borderCurve: 'continuous',
        backgroundColor: background,
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
      }}
    >
      {children}
    </View>
  );
}
