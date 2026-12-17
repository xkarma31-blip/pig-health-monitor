import React from 'react';
import { Text, View } from 'react-native';
import { useTheme, readableSecondary } from '../../theme';
import { IconChip } from './IconChip';

type EmptyStateProps = {
  icon: React.ReactNode;
  title: string;
  message: string;
};

export function EmptyState({ icon, title, message }: EmptyStateProps) {
  const theme = useTheme();
  const { colors, spacing, typography } = theme;
  return (
    <View
      style={{
        alignItems: 'center',
        justifyContent: 'center',
        paddingVertical: spacing.xxl,
        paddingHorizontal: spacing.xl,
      }}
      accessible
      accessibilityLabel={`${title}. ${message}`}
    >
      <IconChip background={colors.accentSoft} size={56}>
        {icon}
      </IconChip>
      <Text style={[typography.headline, { color: colors.textPrimary, marginTop: spacing.lg, textAlign: 'center' }]}>
        {title}
      </Text>
      <Text
        style={[
          typography.bodySmall,
          { color: readableSecondary(theme), marginTop: spacing.xs + 2, textAlign: 'center', maxWidth: 290 },
        ]}
      >
        {message}
      </Text>
    </View>
  );
}
