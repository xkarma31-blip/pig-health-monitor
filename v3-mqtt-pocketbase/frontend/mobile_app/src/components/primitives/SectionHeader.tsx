import React from 'react';
import { Text, TouchableOpacity, View } from 'react-native';
import { useTheme, readableSecondary } from '../../theme';

type SectionHeaderProps = {
  title: string;
  /** Quiet trailing text, e.g. "4 monitored". */
  trailing?: string;
  /** Tappable trailing action, e.g. "See all". */
  action?: { label: string; onPress: () => void };
};

/** Bold sentence-case section title with an optional quiet trailing label. */
export function SectionHeader({ title, trailing, action }: SectionHeaderProps) {
  const theme = useTheme();
  const { colors, spacing, typography } = theme;
  return (
    <View
      style={{
        flexDirection: 'row',
        alignItems: 'baseline',
        justifyContent: 'space-between',
        marginBottom: spacing.md,
        paddingHorizontal: spacing.xs,
      }}
    >
      <Text accessibilityRole="header" style={[typography.sectionTitle, { color: colors.textPrimary }]}>
        {title}
      </Text>
      {action ? (
        <TouchableOpacity
          onPress={action.onPress}
          accessibilityRole="button"
          accessibilityLabel={action.label}
          style={{ minHeight: 44, justifyContent: 'center', paddingLeft: spacing.md }}
        >
          <Text style={[typography.body, { color: colors.accent, fontWeight: '600' }]}>{action.label}</Text>
        </TouchableOpacity>
      ) : trailing ? (
        <Text style={[typography.bodySmall, { color: readableSecondary(theme) }]}>{trailing}</Text>
      ) : null}
    </View>
  );
}
