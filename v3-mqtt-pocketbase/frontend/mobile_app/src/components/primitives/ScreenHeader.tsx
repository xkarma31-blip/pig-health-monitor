import React, { ReactNode } from 'react';
import { Text, View } from 'react-native';
import { useTheme, readableSecondary } from '../../theme';

type ScreenHeaderProps = {
  title: string;
  subtitle?: string;
  /** Small row above the title (brand mark, back link). */
  top?: ReactNode;
  /** Trailing control aligned with the title (buttons, status). */
  right?: ReactNode;
  children?: ReactNode;
};

/** iOS-style large title header shared by the tab screens. */
export function ScreenHeader({ title, subtitle, top, right, children }: ScreenHeaderProps) {
  const theme = useTheme();
  const { colors, spacing, typography } = theme;
  return (
    <View style={{ marginBottom: spacing.lg }}>
      {top ? <View style={{ marginBottom: spacing.md }}>{top}</View> : null}
      <View style={{ flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <Text
          accessibilityRole="header"
          numberOfLines={1}
          style={[typography.largeTitle, { color: colors.textPrimary, flexShrink: 1 }]}
        >
          {title}
        </Text>
        {right ? <View style={{ marginLeft: spacing.md, paddingBottom: spacing.xs }}>{right}</View> : null}
      </View>
      {subtitle ? (
        <Text style={[typography.callout, { color: readableSecondary(theme), marginTop: spacing.xs }]}>
          {subtitle}
        </Text>
      ) : null}
      {children}
    </View>
  );
}
