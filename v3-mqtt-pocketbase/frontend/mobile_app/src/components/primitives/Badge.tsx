import React, { ReactNode } from 'react';
import { Text, View } from 'react-native';
import { useTheme, statusColor, readableStatus, type Status } from '../../theme';

type BadgeProps = {
  label: string;
  status?: Status;
  icon?: ReactNode;
  /** Leading status dot — pairs colour with a visible word. */
  dot?: boolean;
};

export function Badge({ label, status = 'neutral', icon, dot = false }: BadgeProps) {
  const theme = useTheme();
  const { colors, radius, spacing, typography } = theme;
  const { fg, bg } = statusColor(colors, status);
  const textColor = status === 'neutral' ? colors.textSecondary : readableStatus(theme, fg);

  return (
    <View
      style={{
        flexDirection: 'row',
        alignItems: 'center',
        paddingVertical: spacing.xs + 1,
        paddingHorizontal: spacing.md,
        alignSelf: 'flex-start',
        backgroundColor: bg,
        borderRadius: radius.pill,
      }}
    >
      {dot ? (
        <View
          style={{
            width: 7,
            height: 7,
            borderRadius: radius.pill,
            backgroundColor: fg,
            marginRight: spacing.xs + 2,
          }}
        />
      ) : null}
      {icon}
      <Text style={[typography.label, { color: textColor, marginLeft: icon ? 5 : 0, fontSize: 14 }]}>{label}</Text>
    </View>
  );
}
