import React, { ReactNode, useState } from 'react';
import { Text, TouchableOpacity, View } from 'react-native';
import Svg, { Path } from 'react-native-svg';
import { useTheme, readableSecondary } from '../../theme';
import { haptic } from '../../utils/haptics';

type DisclosureProps = { title: string; children: ReactNode; defaultOpen?: boolean };

/** Tap-to-expand footnote block: keeps required fine print one tap away. */
export function Disclosure({ title, children, defaultOpen = false }: DisclosureProps) {
  const theme = useTheme();
  const { colors, spacing, typography } = theme;
  const [open, setOpen] = useState(defaultOpen);
  return (
    <View>
      <TouchableOpacity
        onPress={() => {
          haptic('light');
          setOpen((o) => !o);
        }}
        activeOpacity={0.6}
        accessibilityRole="button"
        accessibilityLabel={title}
        accessibilityState={{ expanded: open }}
        accessibilityHint={open ? 'Hides the details' : 'Shows the details'}
        style={{ flexDirection: 'row', alignItems: 'center', minHeight: 44, paddingHorizontal: spacing.xs }}
      >
        <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontWeight: '600', flex: 1 }]}>
          {title}
        </Text>
        <Svg width={16} height={16} viewBox="0 0 24 24" style={{ transform: [{ rotate: open ? '90deg' : '0deg' }] }}>
          <Path
            d="M9 5l7 7-7 7"
            stroke={colors.textSecondary}
            strokeWidth={2.2}
            strokeLinecap="round"
            strokeLinejoin="round"
            fill="none"
          />
        </Svg>
      </TouchableOpacity>
      {open ? <View style={{ paddingHorizontal: spacing.xs, paddingBottom: spacing.md }}>{children}</View> : null}
    </View>
  );
}
