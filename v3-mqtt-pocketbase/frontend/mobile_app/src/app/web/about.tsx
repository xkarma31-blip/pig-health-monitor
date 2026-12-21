import React from 'react';
import { View, Text, ScrollView } from 'react-native';
import { useTheme, readableSecondary } from '../../theme';
import { APP_VERSION } from '../../constants/app-info';

export default function AboutScreen() {
  const theme = useTheme();
  const { colors, spacing, typography } = theme;

  const features = [
    'Thermal screening with an MLX90640 sensor on the Raspberry Pi edge unit',
    'Barn audio streaming from the ESP32-S3 microphone for cough classification',
    'Occupancy-gated thermal alerts with a screening disclaimer (not a diagnosis)',
    'Local-first PocketBase storage with cloud sync when an uplink is available',
    'Mobile and web dashboards from one Expo codebase',
  ];

  const stack = [
    'React Native & Expo (Android, iOS, Web)',
    'PocketBase (self-hosted, local-first)',
    'MQTT bridge + OpenResty API gateway',
    'Raspberry Pi edge service (thermal, ambient, audio)',
    'ONNX cough classifier (Cnn14)',
  ];

  return (
    <ScrollView
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={{ padding: spacing.lg, paddingBottom: spacing.xxl + 60 }}
    >
      <Text style={[typography.h1, { color: colors.textPrimary }]}>About PigPulse</Text>

      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.body, { color: colors.textPrimary, lineHeight: 24 }]}>
          PigPulse is a swine health monitoring system that combines thermal screening and
          acoustic cough detection with a local-first edge pipeline for barn deployment.
        </Text>
      </View>

      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.caption, { color: readableSecondary(theme), marginBottom: spacing.sm }]}>Version</Text>
        <Text style={[typography.bodySmall, { color: colors.textSecondary }]}>v{APP_VERSION}</Text>
      </View>

      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.caption, { color: readableSecondary(theme), marginBottom: spacing.sm }]}>Features</Text>
        <View style={{ gap: spacing.sm }}>
          {features.map((line) => (
            <Text key={line} style={[typography.body, { color: colors.textPrimary }]}>• {line}</Text>
          ))}
        </View>
      </View>

      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.caption, { color: readableSecondary(theme), marginBottom: spacing.sm }]}>Built with</Text>
        <View style={{ gap: spacing.sm }}>
          {stack.map((line) => (
            <Text key={line} style={[typography.body, { color: colors.textPrimary }]}>• {line}</Text>
          ))}
        </View>
      </View>

      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.caption, { color: readableSecondary(theme), marginBottom: spacing.sm }]}>Web app</Text>
        <Text style={[typography.body, { color: colors.textPrimary }]}>https://pigpulse.expo.app</Text>
      </View>

      <View style={{ marginTop: spacing.xl }}>
        <Text style={[typography.caption, { color: readableSecondary(theme), marginBottom: spacing.sm }]}>License</Text>
        <Text style={[typography.bodySmall, { color: colors.textSecondary }]}>
          This software is licensed under the MIT License. See LICENSE file for details.
        </Text>
      </View>
    </ScrollView>
  );
}

