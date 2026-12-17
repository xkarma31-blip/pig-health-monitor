import React, { ReactNode, isValidElement, Children } from 'react';
import { StyleSheet, View } from 'react-native';
import { useTheme, elevation } from '../../theme';

type ListGroupProps = {
  children: ReactNode;
  /** Left inset of the hairline dividers; defaults to the row text edge. */
  dividerInset?: number;
};

/** Inset-grouped list: one rounded surface, hairline dividers aligned to the row text. */
export function ListGroup({ children, dividerInset }: ListGroupProps) {
  const theme = useTheme();
  const { colors, radius, spacing } = theme;
  const items = Children.toArray(children).filter(isValidElement);
  const inset = dividerInset ?? spacing.lg + 38 + spacing.md;

  return (
    <View
      style={{
        backgroundColor: colors.surface,
        borderRadius: radius.lg,
        borderCurve: 'continuous',
        ...elevation(theme, 1),
      }}
    >
      <View style={{ borderRadius: radius.lg, borderCurve: 'continuous', overflow: 'hidden' }}>
      {items.map((child, i) => (
        <View key={i}>
          {child}
          {i < items.length - 1 && (
            <View
              style={{
                height: StyleSheet.hairlineWidth,
                marginLeft: inset,
                backgroundColor: colors.divider,
              }}
            />
          )}
        </View>
      ))}
      </View>
    </View>
  );
}
