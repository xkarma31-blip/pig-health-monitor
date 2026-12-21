import { useEffect, useRef, useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, Platform, StyleSheet, ActivityIndicator, ScrollView } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useTheme, elevation, readableSecondary, readableStatus } from '../theme';
import { ActionButton, BrandWordmark, SegmentedControl, WarningIcon, CheckIcon } from '../components/primitives';
import { haptic } from '../utils/haptics';
import { goBackOrHome } from '../utils/navigation';
import { loginWithEmail, loginAdmin } from '../utils/pocketbase-auth';

type Role = 'user' | 'admin';

export default function LoginScreen() {
  const params = useLocalSearchParams<{ role?: string }>();
  const initialRole: Role = params.role === 'admin' ? 'admin' : 'user';
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<Role>(initialRole);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [confirmGuest, setConfirmGuest] = useState(false);
  const navTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;

  const isWeb = Platform.OS === 'web';

  useEffect(() => {
    return () => {
      if (navTimer.current) clearTimeout(navTimer.current);
    };
  }, []);

  const handleLogin = async () => {
    if (!email || !password) {
      haptic('warning');
      setError('Please enter both email and password.');
      setSuccess(false);
      return;
    }

    setLoading(true);
    setError(null);
    setSuccess(false);

    try {
      if (role === 'admin') {
        await loginAdmin(email, password);
      } else {
        await loginWithEmail(email, password);
      }
      haptic('success');
      setSuccess(true);
      setError(null);
      // Admin accounts land on the technician dashboard (/web/*), which is
      // admin-gated; end-user accounts land on the mobile tabs.
      const destination = role === 'admin' ? '/web/dashboard' : '/tabs';
      navTimer.current = setTimeout(() => router.replace(destination), 600);
    } catch (err: unknown) {
      haptic('error');
      const msg = err instanceof Error ? err.message : 'Invalid credentials.';
      setError(msg);
      setSuccess(false);
    } finally {
      setLoading(false);
    }
  };

  const handleGuestAccess = () => {
    haptic('light');
    setConfirmGuest(true);
  };

  const confirmGuestAccess = () => {
    haptic('light');
    setConfirmGuest(false);
    router.replace('/tabs');
  };

  return (
    <ScrollView
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={styles.scroll}
      keyboardShouldPersistTaps="handled"
    >
      <View style={styles.content}>
        <TouchableOpacity
          style={[styles.closeBtn, { backgroundColor: colors.surface, ...elevation(theme, 1) }]}
          onPress={() => { haptic('light'); goBackOrHome(router); }}
          accessibilityRole="button"
          accessibilityLabel="Close login"
          accessibilityHint="Returns to the previous screen"
        >
          <Text style={[typography.headline, { color: readableSecondary(theme) }]}>✕</Text>
        </TouchableOpacity>

        <View style={{ alignItems: 'center', marginTop: spacing.xxl }}>
          <BrandWordmark height={40} />
        </View>

        <Text accessibilityRole="header" style={[typography.largeTitle, styles.centered, { color: colors.textPrimary, marginTop: spacing.xxl }]}>
          Sign in
        </Text>
        <Text style={[typography.callout, styles.centered, { color: readableSecondary(theme), marginTop: spacing.xs, marginBottom: spacing.xl }]}>
          Access your farm monitoring dashboard
        </Text>

        {/* Role toggle — both roles read live data; admin opens the technician dashboard */}
        <SegmentedControl<Role>
          options={[
            { key: 'user', label: 'End-user' },
            { key: 'admin', label: 'Admin' },
          ]}
          value={role}
          onChange={(next) => {
            setRole(next);
            setError(null);
            setConfirmGuest(false);
          }}
        />
        <Text style={[typography.footnote, styles.centered, { color: readableSecondary(theme), marginTop: spacing.sm, marginBottom: spacing.xl }]}>
          {role === 'admin'
            ? 'Admin — technician dashboard for devices, alerts and analytics.'
            : 'End-user — live herd data and pig enrollment.'}
        </Text>

        {/* Grouped fields, like iOS Settings */}
        <View
          style={{
            backgroundColor: colors.surface,
            borderRadius: radius.lg,
            borderCurve: 'continuous',
            ...elevation(theme, 1),
          }}
        >
          <View style={styles.field}>
            <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontWeight: '600', width: 104 }]}>Email</Text>
            <TextInput
              style={[styles.input, typography.callout, { color: colors.textPrimary }]}
              placeholder={role === 'admin' ? 'admin@example.com' : 'farmer@example.com'}
              placeholderTextColor={colors.textSecondary}
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="email-address"
              accessibilityLabel="Email address"
            />
          </View>
          <View style={{ height: StyleSheet.hairlineWidth, marginLeft: spacing.lg, backgroundColor: colors.divider }} />
          <View style={styles.field}>
            <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontWeight: '600', width: 104 }]}>Password</Text>
            <TextInput
              style={[styles.input, typography.callout, { color: colors.textPrimary }]}
              placeholder="Required"
              placeholderTextColor={colors.textSecondary}
              value={password}
              onChangeText={setPassword}
              secureTextEntry
              returnKeyType="done"
              onSubmitEditing={handleLogin}
              accessibilityLabel="Password"
            />
          </View>
        </View>

        <View style={{ marginTop: spacing.xl }}>
          <ActionButton
            onPress={handleLogin}
            disabled={loading}
            accessibilityLabel="Authenticate"
          >
            {loading ? (
              <ActivityIndicator color={colors.onAccent} />
            ) : (
              <Text style={[typography.headline, { color: colors.onAccent }]}>Sign in</Text>
            )}
          </ActionButton>
        </View>

        {error && (
          <View style={[styles.feedback, { backgroundColor: colors.alertSoft, borderRadius: radius.md }]} accessibilityLiveRegion="polite">
            <WarningIcon size={18} color={colors.alert} />
            <Text style={[typography.bodySmall, styles.feedbackText, { color: readableStatus(theme, colors.alert) }]}>{error}</Text>
          </View>
        )}

        {success && (
          <View style={[styles.feedback, { backgroundColor: colors.healthySoft, borderRadius: radius.md }]} accessibilityLiveRegion="polite">
            <CheckIcon size={18} color={colors.healthy} />
            <Text style={[typography.bodySmall, styles.feedbackText, { color: readableStatus(theme, colors.healthy) }]}>
              {role === 'admin' ? 'Signed in — opening technician dashboard' : 'Signed in — opening PigPulse'}
            </Text>
          </View>
        )}

        <TouchableOpacity
          style={styles.guestBtn}
          onPress={handleGuestAccess}
          accessibilityRole="button"
          accessibilityLabel="Continue as guest"
        >
          <Text style={[typography.headline, { color: colors.accent }]}>Continue as guest</Text>
        </TouchableOpacity>

        {confirmGuest && (
          <View
            style={[styles.confirm, { backgroundColor: colors.surface, borderRadius: radius.lg, borderColor: colors.border }]}
            accessibilityLiveRegion="polite"
          >
            <Text style={[typography.body, { color: colors.textPrimary, fontWeight: '700' }]}>Continue as guest?</Text>
            <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: spacing.xs }]}>
              Guest mode shows sample figures only. Sign in for live herd data from your farm.
            </Text>
            <View style={styles.confirmActions}>
              <ActionButton
                onPress={() => { haptic('light'); setConfirmGuest(false); }}
                variant="secondary"
                accessibilityLabel="Cancel guest access"
              >
                Cancel
              </ActionButton>
              <ActionButton
                onPress={confirmGuestAccess}
                accessibilityLabel="Confirm continue as guest"
              >
                Continue as guest
              </ActionButton>
            </View>
          </View>
        )}

        <Text style={[typography.footnote, styles.centered, { color: readableSecondary(theme), marginTop: spacing.sm }]}>
          {isWeb
            ? 'Web sign-in requires a directly reachable PocketBase. The public web deployment is read-only.'
            : 'Self-hosted PocketBase auth.'}
        </Text>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { flexGrow: 1, justifyContent: 'center', padding: 20 },
  content: { width: '100%', maxWidth: 420, alignSelf: 'center', paddingVertical: 24 },
  centered: { textAlign: 'center' },
  closeBtn: {
    position: 'absolute',
    top: 0,
    right: 0,
    width: 44,
    height: 44,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: 22,
    zIndex: 10,
  },
  field: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 16, minHeight: 56 },
  input: { flex: 1, minHeight: 48 },
  feedback: { flexDirection: 'row', alignItems: 'center', marginTop: 16, padding: 14 },
  feedbackText: { flex: 1, marginLeft: 10, fontWeight: '600' },
  guestBtn: { minHeight: 48, alignItems: 'center', justifyContent: 'center', marginTop: 12 },
  confirm: { marginTop: 12, padding: 16, borderWidth: 1, gap: 4 },
  confirmActions: { flexDirection: 'row', gap: 10, marginTop: 12 },
});
