import React, { useEffect, useMemo, useState } from 'react';
import {
  Animated,
  Modal,
  Platform,
  ScrollView,
  Text,
  TextInput,
  TouchableOpacity,
  View,
  StyleSheet,
} from 'react-native';
import { useTheme, readableSecondary, type Status } from '../../theme';
import { useAuth } from '../../hooks/useAuth';
import { enrollPig, subscribeRoster } from '../../utils/pocketbase-data';
import { useBreakpoint } from '../../hooks/useBreakpoint';
import {
  ActionButton,
  EmptyState,
  ListGroup,
  ListRow,
  PigPlusIcon,
  PlusIcon,
  Skeleton,
  useToast,
} from '../../components/primitives';
import { ChevronLeftIcon } from '../../components/primitives/Icons';
import { playSound } from '../../utils/sounds';
import { haptic } from '../../utils/haptics';
import { useRouter } from 'expo-router';

type Pig = {
  id: string;
  name: string;
  enrolled: string;
  breed?: string;
  temp?: string;
  status: Status;
  trend?: number[];
};

type LoadState = 'loading' | 'ready' | 'error';

function formatEnrolled(value: unknown): string {
  // PocketBase datetimes are "YYYY-MM-DD HH:MM:SS.sssZ" (space, not T), which
  // Date.parse rejects in some engines; numeric timestamps may be s or ms.
  const ts =
    typeof value === 'number'
      ? (value > 1e12 ? value : value * 1000)
      : Date.parse(String(value ?? '').replace(' ', 'T'));
  if (!Number.isFinite(ts)) return 'Enrollment date unavailable';
  return `Enrolled ${new Date(ts).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`;
}

/** Live `pigs.tags` is a JSON object ({ breed, age }); accept legacy arrays too. */
function tagTokens(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map((t) => String(t).toUpperCase());
  if (raw && typeof raw === 'object') {
    const out: string[] = [];
    for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
      if (value === true) out.push(key.toUpperCase());
      if (typeof value === 'string' && /^(fever|cough|critical|watch|alert)$/i.test(value.trim())) {
        out.push(value.trim().toUpperCase());
      }
    }
    return out;
  }
  return [];
}

function pigStatus(record: Record<string, unknown>): Status {
  const hs = String(record.healthStatus || 'NORMAL').toUpperCase();
  const tags = tagTokens(record.tags);
  if (hs === 'CRITICAL' || hs === 'FEVER' || hs === 'ALERT' || tags.some((t) => t === 'FEVER' || t === 'CRITICAL')) return 'alert';
  if (hs === 'ELEVATED' || hs === 'WATCH' || tags.some((t) => t === 'COUGH' || t === 'WATCH')) return 'watch';
  return 'healthy';
}

function statusWord(status: Status): string {
  if (status === 'alert') return 'Alert';
  if (status === 'watch') return 'Watch';
  if (status === 'healthy') return 'Normal';
  return 'Unknown';
}

function mapPig(id: string, record: Record<string, unknown>): Pig {
  const tags =
    record.tags && typeof record.tags === 'object' && !Array.isArray(record.tags)
      ? (record.tags as Record<string, unknown>)
      : {};
  const breed = tags.breed != null && String(tags.breed).trim() ? String(tags.breed).trim() : undefined;
  return {
    id,
    name: String(record.name || `Pig ${id.slice(0, 4)}`),
    enrolled: formatEnrolled(record.created ?? record.enrolledAt),
    breed,
    // Only show a temperature when the record actually carries one — the live
    // pigs collection has no `temp` field, so absence stays blank.
    temp: typeof record.temp === 'string' && record.temp.trim() ? record.temp : undefined,
    status: pigStatus(record),
  };
}

function EnrollModal({
  visible,
  onClose,
  onSubmit,
  saving,
  error,
}: {
  visible: boolean;
  onClose: () => void;
  onSubmit: (name: string) => void;
  saving: boolean;
  error: string | null;
}) {
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;
  const [name, setName] = useState('');

  const close = () => {
    if (saving) return;
    setName('');
    onClose();
  };

  const submit = () => {
    const trimmed = name.trim();
    if (!trimmed || saving) return;
    onSubmit(trimmed);
  };

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={close}>
      <View style={[styles.modalScrim, { backgroundColor: colors.overlay + '99' }]}>
        <View
          style={[
            styles.modalCard,
            { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.xl },
          ]}
        >
          <Text style={[typography.title, { color: colors.textPrimary }]}>Enroll new pig</Text>
          <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 6 }]}>
            Adds this pig to the roster. The barn mic (s3-mic-01) monitors the whole pen — readings apply to the group.
          </Text>
          <TextInput
            value={name}
            onChangeText={setName}
            placeholder="Pig name, e.g. Wilbur"
            placeholderTextColor={readableSecondary(theme)}
            autoFocus
            editable={!saving}
            onSubmitEditing={submit}
            style={[
              typography.body,
              styles.nameInput,
              {
                color: colors.textPrimary,
                backgroundColor: colors.backgroundVariant,
                borderColor: colors.border,
                borderRadius: radius.md,
                marginTop: spacing.lg,
              },
            ]}
            accessibilityLabel="Pig name"
          />
          {error ? (
            <View
              accessibilityRole="alert"
              style={[styles.modalError, { backgroundColor: colors.alertSoft, borderRadius: radius.md }]}
            >
              <Text style={[typography.bodySmall, { color: colors.alert, fontSize: 16, fontWeight: '600' }]}>
                {error}
              </Text>
            </View>
          ) : null}
          <View style={styles.modalActions}>
            <TouchableOpacity
              onPress={() => {
                playSound('tap');
                close();
              }}
              disabled={saving}
              style={[styles.modalBtn, { minHeight: 44, justifyContent: 'center', opacity: saving ? 0.5 : 1 }]}
              accessibilityRole="button"
              accessibilityLabel="Cancel enrollment"
            >
              <Text style={[typography.h2, { color: readableSecondary(theme) }]}>Cancel</Text>
            </TouchableOpacity>
            <TouchableOpacity
              onPress={submit}
              disabled={!name.trim() || saving}
              style={[
                styles.modalBtn,
                styles.submitBtn,
                {
                  backgroundColor: colors.accent,
                  borderRadius: radius.md,
                  minHeight: 44,
                  justifyContent: 'center',
                  opacity: !name.trim() || saving ? 0.5 : 1,
                },
              ]}
              accessibilityRole="button"
              accessibilityLabel="Confirm enrollment"
            >
              <Text style={[typography.h2, { color: colors.onAccent }]}>
                {saving ? 'Enrolling…' : 'Enroll'}
              </Text>
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

export default function RosterScreen() {
  const theme = useTheme();
  const { colors, spacing, radius, typography } = theme;
  const { showToast } = useToast();
  const { user } = useAuth();
  const tier = useBreakpoint();
  const [loadState, setLoadState] = useState<LoadState>('loading');
  const [saving, setSaving] = useState(false);
  const router = useRouter();
  const [enrollOpen, setEnrollOpen] = useState(false);
  const [enrollError, setEnrollError] = useState<string | null>(null);
  const [liveHerd, setLiveHerd] = useState<Pig[] | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [scale] = useState(() => new Animated.Value(1));

  // Roster streams from PocketBase. Loading ends on the FIRST real response
  // (success or failure) — no artificial delay.
  useEffect(() => {
    let alive = true;
    const unsub = subscribeRoster(
      (records) => {
        if (!alive) return;
        setLiveHerd(records.map((r, i) => mapPig(String(r.id ?? i), r)));
        setLoadState('ready');
      },
      () => {
        if (!alive) return;
        setLoadState('error');
      },
    );
    return () => {
      alive = false;
      unsub();
    };
  }, [reloadKey]);

  const herd = useMemo(() => liveHerd ?? [], [liveHerd]);

  const sorted = useMemo(
    () =>
      [...herd].sort((a, b) => {
        const rank = (s: Status) => (s === 'alert' ? 0 : s === 'watch' ? 1 : 2);
        return rank(a.status) - rank(b.status);
      }),
    [herd],
  );

  // The deployed web build only has the read-only bridge: there is no write
  // path, so enrollment is offered on native only.
  const web = Platform.OS === 'web';
  const canEnroll = Boolean(user && !user.admin && !web);

  const bounce = () => {
    scale.setValue(1);
    Animated.sequence([
      Animated.timing(scale, { toValue: 0.92, duration: 90, useNativeDriver: true }),
      Animated.spring(scale, { toValue: 1, useNativeDriver: true, speed: 14, bounciness: 12 }),
    ]).start();
  };

  const handleEnroll = async (name: string) => {
    if (!canEnroll || !user) {
      setEnrollError(
        user?.admin
          ? 'Admin sessions are read-only on the roster. Sign in with an end-user account to enroll pigs.'
          : 'Sign in with an end-user account to enroll pigs.',
      );
      return;
    }
    setSaving(true);
    setEnrollError(null);
    try {
      await enrollPig(name, user);
      playSound('success');
      haptic('success');
      showToast(`${name} added to the roster`);
      setEnrollOpen(false);
    } catch {
      setEnrollError('Enrollment failed — check your connection and try again.');
    } finally {
      setSaving(false);
    }
  };

  const contentMax = tier === 'expanded' ? 880 : tier === 'medium' ? 720 : undefined;

  return (
    <ScrollView
      style={[styles.screen, { backgroundColor: colors.bg, flex: 1 }]}
      contentContainerStyle={[
        { padding: spacing.lg, paddingBottom: spacing.xxl + 60 },
        contentMax ? { width: '100%', maxWidth: contentMax, alignSelf: 'center' } : null,
      ]}
      showsVerticalScrollIndicator={false}
    >
      <TouchableOpacity
        style={[styles.backBtn, { backgroundColor: colors.surface, borderRadius: radius.md }]}
        activeOpacity={0.85}
        onPress={() => {
          playSound('tap');
          haptic('light');
          // Explicit tab return — history-back from a tab can land on Home.
          router.navigate('/tabs/live');
        }}
        accessibilityRole="button"
        accessibilityLabel="Back to Live"
        accessibilityHint="Returns to the Live tab"
      >
        <ChevronLeftIcon size={18} color={colors.textPrimary} />
        <Text style={[typography.h2, { color: colors.textPrimary, marginLeft: 6 }]}>Live</Text>
      </TouchableOpacity>
      <Text style={[typography.h1, { color: colors.textPrimary, marginTop: spacing.md }]}>Roster</Text>
      <View style={styles.subtitleRow}>
        <Text style={[typography.bodySmall, { color: readableSecondary(theme), marginTop: 4, flex: 1 }]}>
          Manual enrollment and per-pig health
        </Text>
      </View>

      {canEnroll ? (
        <Animated.View style={{ transform: [{ scale }] }}>
          <TouchableOpacity
            activeOpacity={0.85}
            onPress={() => {
              bounce();
              playSound('tap');
              haptic('light');
              setEnrollError(null);
              setEnrollOpen(true);
            }}
            style={[styles.enrollButton, { backgroundColor: colors.accent, borderRadius: radius.md, paddingVertical: spacing.md + 3 }]}
            accessibilityRole="button"
            accessibilityLabel="Enroll new pig"
            accessibilityHint="Adds a new pig to the roster"
          >
            <PlusIcon size={16} color={colors.onAccent} />
            <Text style={[typography.h2, { color: colors.onAccent, marginLeft: 8, fontSize: 16 }]}>Enroll new pig</Text>
          </TouchableOpacity>
        </Animated.View>
      ) : (
        <View
          style={[
            styles.notice,
            { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.md },
          ]}
        >
          <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16, lineHeight: 22 }]}>
            {web
              ? 'Enrolling is available in the PigPulse mobile app. This web view is read-only.'
              : user?.admin
                ? 'Admin sessions are read-only on the roster. Sign in with an end-user account to enroll pigs.'
                : 'Guest mode is read-only. Sign in with an end-user account to enroll pigs.'}
          </Text>
          {!web ? (
            <View style={{ marginTop: spacing.sm, alignSelf: 'flex-start' }}>
              <ActionButton
                variant="secondary"
                onPress={() => {
                  playSound('tap');
                  router.push('/login?role=user');
                }}
                accessibilityLabel={user?.admin ? 'Sign in as end-user' : 'Sign in to enroll pigs'}
              >
                {user?.admin ? 'Sign in as end-user' : 'Sign in'}
              </ActionButton>
            </View>
          ) : null}
        </View>
      )}

      <View style={{ marginTop: spacing.xl }}>
        <View style={styles.sectionHead}>
          <Text style={[typography.caption, { color: readableSecondary(theme) }]}>Active herd</Text>
          <Text style={[typography.bodySmall, { color: readableSecondary(theme), fontSize: 16 }]}>
            {sorted.length} {sorted.length === 1 ? 'pig' : 'pigs'}
          </Text>
        </View>
        {loadState === 'error' && liveHerd !== null ? (
          <View
            accessibilityRole="alert"
            style={[
              styles.inlineError,
              { backgroundColor: colors.watchSoft, borderRadius: radius.md },
            ]}
          >
            <Text style={[typography.bodySmall, { color: colors.textPrimary, flex: 1, fontSize: 16 }]}>
              Live roster unavailable — showing the last loaded herd.
            </Text>
            <TouchableOpacity
              onPress={() => {
                setLoadState('loading');
                setReloadKey((k) => k + 1);
              }}
              accessibilityRole="button"
              accessibilityLabel="Retry loading roster"
              style={styles.retryBtn}
            >
              <Text style={[typography.body, { color: colors.textPrimary, fontSize: 16, fontWeight: '700' }]}>
                Retry
              </Text>
            </TouchableOpacity>
          </View>
        ) : null}
        {loadState === 'loading' && liveHerd === null ? (
          <Skeleton rows={3} />
        ) : loadState === 'error' && liveHerd === null ? (
          <ListGroup>
            <EmptyState
              icon={<PigPlusIcon size={18} color={colors.alert} />}
              title="Couldn't load the roster"
              message="Something went wrong reaching the data source. Check your connection and try again."
            />
            <View style={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.lg }}>
              <ActionButton
                variant="secondary"
                onPress={() => {
                  setLoadState('loading');
                  setReloadKey((k) => k + 1);
                }}
                accessibilityLabel="Retry loading roster"
              >
                Retry
              </ActionButton>
            </View>
          </ListGroup>
        ) : sorted.length === 0 ? (
          <ListGroup>
            <EmptyState
              icon={<PigPlusIcon size={18} color={colors.accent} />}
              title="No pigs enrolled yet"
              message={
                canEnroll
                  ? 'Tap "Enroll new pig" above to add your first one to the roster.'
                  : 'Pigs enrolled from an end-user account will appear here.'
              }
            />
          </ListGroup>
        ) : (
          <ListGroup>
            {sorted.map((pig, i) => (
              <ListRow
                key={pig.id}
                title={pig.name}
                subtitle={pig.breed ? `${pig.enrolled} · ${pig.breed}` : pig.enrolled}
                value={pig.temp}
                status={pig.status}
                statusLabel={statusWord(pig.status)}
                trend={pig.trend}
                index={i}
              />
            ))}
          </ListGroup>
        )}
      </View>

      <EnrollModal
        // Remount on open/close so each dialog starts with a fresh form while
        // a failed submit keeps the typed name for retry.
        key={enrollOpen ? 'enroll-open' : 'enroll-closed'}
        visible={enrollOpen}
        onClose={() => {
          setEnrollOpen(false);
          setEnrollError(null);
        }}
        onSubmit={handleEnroll}
        saving={saving}
        error={enrollError}
      />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  subtitleRow: { flexDirection: 'row', alignItems: 'center', marginBottom: 20 },
  backBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    paddingHorizontal: 12,
    paddingVertical: 10,
    minHeight: 44,
  },
  enrollButton: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', minHeight: 44 },
  notice: { borderWidth: StyleSheet.hairlineWidth, padding: 16 },
  inlineError: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 6,
    paddingLeft: 12,
    marginBottom: 8,
  },
  retryBtn: { minHeight: 44, minWidth: 44, paddingHorizontal: 12, alignItems: 'center', justifyContent: 'center' },
  sectionHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 8 },
  modalScrim: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24 },
  modalCard: { width: '100%', maxWidth: 420 },
  nameInput: {
    borderWidth: 1,
    paddingVertical: 12,
    paddingHorizontal: 14,
    minHeight: 44,
  },
  modalError: { marginTop: 12, padding: 12 },
  modalActions: { flexDirection: 'row', justifyContent: 'flex-end', marginTop: 20 },
  modalBtn: { paddingHorizontal: 16, paddingVertical: 10 },
  submitBtn: { marginLeft: 10, paddingHorizontal: 22 },
});
