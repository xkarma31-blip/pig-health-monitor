import React, { useEffect, useRef, useState } from 'react';
import { View, Text, StyleSheet, Image, Platform, TouchableOpacity } from 'react-native';
import { playRemoteWav } from '../utils/native-wav';
import { useTheme } from '../theme';
import { ThermalLiveView } from './ThermalLiveView';
import { useBreakpoint } from '../hooks/useBreakpoint';
import type { PiThermalSnapshot } from '../hooks/usePiThermal';
import { ambientFreshnessView, type AmbientTone } from '../utils/ambient-freshness';
import { usePiCctv } from '../hooks/usePiCctv';
import { ironRgb } from '../utils/thermal-palette';
import { telemetryTime } from '../utils/telemetry-time';
import { fetchPiAudioChunk, fetchPiCameraAudio, piEspStreamUrl } from '../utils/pi-thermal';
import { piClock, pickAligned } from '../utils/pi-clock';
import { explainThermalFrameError, screeningLabel, thermalSubtitle } from '../utils/thermal-diagnostics';
import { audioHint, cctvStatus, resolveCctvMode, type CctvMode } from '../utils/cctv-control';
import { CCTV_ENABLED } from '../utils/feature-flags';
import { isPcmStreamSupported, startPcmStream, type PcmStreamState } from '../utils/pcm-stream';
import { usePiNow } from '../hooks/usePiNow';
import CoughClassifierCard from './CoughClassifierCard';

/**
 * LiveThermalPanel — the shared live barn view (the Pi console's data, in the
 * app theme). Used by the Live tab and the full-screen /thermal route.
 *
 * Four honest states — a simulation is never dressed as live data:
 *   LIVE        console frames arriving → real frame + markers + stats
 *   LIVE STATS  console unreachable, fresh PocketBase row → real numbers,
 *               image area states "camera frames unavailable"
 *   LAST KNOWN  only a stale PocketBase row → real numbers, age-stamped
 *   OFFLINE     nothing reachable → no imagery at all; guidance + auto-retry
 */

/**
 * Format a temperature reading. A non-positive value is NOT a reading: the
 * bridge stores 0 in `temperature`/`bodyTemp` for an absent field, and printing
 * that as "0.00°C" would invent a measurement. Such values render as "—".
 */
const fmtC = (v: number | undefined | null) =>
  typeof v === 'number' && Number.isFinite(v) && v > 0 ? `${v.toFixed(2)}°C` : '—';

/**
 * A valid 44-byte WAV with zero samples — silence, used only to unlock an
 * audio element inside a user gesture.
 */
const SILENT_WAV =
  'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA=';

/**
 * Create an <audio> element and play() it *inside* a user gesture.
 *
 * A capture takes seconds, so by the time the blob exists the gesture is long
 * over. Strict mobile browsers reject that later play() (Safari raises
 * NotAllowedError, and the button then says Mute while nothing plays — exactly
 * the "I can't hear the mic" symptom). Playing a silent source during the
 * gesture marks the element as user-activated, so the real audio is allowed.
 *
 * Returns null off the web, or if the browser refuses even the silent play —
 * callers then fall back to a fresh element.
 */
function unlockAudioElement(): HTMLAudioElement | null {
  if (Platform.OS !== 'web' || typeof Audio === 'undefined') return null;
  try {
    const el = new Audio();
    el.setAttribute('playsinline', '');
    el.preload = 'auto';
    el.src = SILENT_WAV;
    void el.play().catch(() => {
      /* the real play() below still reports honestly if this was refused */
    });
    return el;
  } catch {
    return null;
  }
}

function agoLabel(ts: unknown, now: number): string {
  const t = telemetryTime(ts);
  if (!Number.isFinite(t)) return 'unknown';
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 90) return `${s}s ago`;
  if (s < 5400) return `${Math.round(s / 60)}m ago`;
  return `${Math.round(s / 3600)}h ago`;
}

type Chip = { text: string; fg: string; bg: string };

/**
 * State of a sound toggle (barn mic / camera audio).
 *   idle      muted, nothing requested
 *   starting  request in flight (no chunk yet)
 *   playing   a chunk is playing right now
 *   waiting   chunk finished, fetching the next one
 *   noaudio   the source answered but produced no audio (honest failure)
 */
type SoundStatus = 'idle' | 'starting' | 'playing' | 'waiting' | 'noaudio';

/**
 * Turn the upstream's own plain-text failure reason into honest UI copy.
 *
 * The Pi answers 503 with a short explanation ("ESP mic not connected -
 * nothing to record", "camera audio busy - another capture in progress", …).
 * Collapsing every failure into "unreachable" hides the real cause, so the
 * known reasons get their own line and an unknown one is passed through
 * (trimmed) instead of being mislabelled.
 */
function reasonLine(reason: string | null, kind: 'mic' | 'camera'): string {
  const raw = (reason || '').trim();
  const r = raw.toLowerCase();
  const subject = kind === 'mic' ? 'mic' : 'camera';
  if (!r) return `No ${subject} audio — ${subject} unreachable`;
  if (kind === 'camera' && r.includes('busy')) {
    return 'Camera audio busy — another capture in progress';
  }
  if (r.includes('not connected') || r.includes('nothing to record') || r.includes('not associated')) {
    return `No ${subject} audio — ${subject} not connected`;
  }
  if (r.includes('credential') || r.includes('not configured') || r.includes('not set')) {
    return `No ${subject} audio — credentials not configured`;
  }
  if (r.includes('timeout') || r.includes('timed out')) {
    return `No ${subject} audio — ${subject} timed out`;
  }
  if (r.includes('unreachable') || r.includes('refused') || r.includes('no route') || r.includes('unavailable')) {
    return `No ${subject} audio — ${subject} unreachable`;
  }
  const short = raw.length > 60 ? `${raw.slice(0, 57)}…` : raw;
  return `No ${subject} audio — ${short}`;
}

/** Header subtitle for the current data state (shared by both screens). */
export function piSubtitle(pi: PiThermalSnapshot): string {
  return thermalSubtitle({
    live: pi.live,
    frame: pi.frame,
    pbStats: pi.pbStats,
    pbFresh: pi.pbFresh,
    now: pi.now,
    frameError: pi.frameError,
    ago: pi.pbStats ? agoLabel(pi.pbStats.timestamp, pi.now) : undefined,
  });
}

function StatCard({ label, value, sub, chip }: { label: string; value: string; sub?: string; chip?: Chip }) {
  const { colors, spacing, radius, typography } = useTheme();
  return (
    <View
      style={[
        styles.statCard,
        { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.lg, padding: spacing.md },
      ]}
    >
      <Text style={[typography.caption, { color: colors.textMuted }]}>{label.toUpperCase()}</Text>
      <Text style={[typography.stat, { color: colors.textPrimary, fontSize: 22, marginTop: 2 }]}>{value}</Text>
      {sub ? (
        <Text style={[typography.bodySmall, { color: colors.textMuted, marginTop: 2, fontSize: 14 }]}>{sub}</Text>
      ) : null}
      {chip ? (
        <View
          style={{
            alignSelf: 'flex-start',
            marginTop: 6,
            backgroundColor: chip.bg,
            borderRadius: radius.pill,
            paddingHorizontal: 9,
            paddingVertical: 3,
          }}
        >
          <Text style={[typography.label, { color: chip.fg }]}>{chip.text}</Text>
        </View>
      ) : null}
    </View>
  );
}

function LegendBar({ min, max }: { min: number; max: number }) {
  const { colors, spacing, radius, typography } = useTheme();
  const SEGMENTS = 32;
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: spacing.sm, width: '100%', maxWidth: 720 }}>
      <Text style={[typography.bodySmall, { color: colors.textMuted, fontSize: 13, marginRight: 8 }]}>
        {min.toFixed(1)}°C
      </Text>
      <View style={{ flex: 1, flexDirection: 'row', height: 10, borderRadius: radius.pill, overflow: 'hidden' }}>
        {Array.from({ length: SEGMENTS }).map((_, i) => {
          const [r, g, b] = ironRgb(i / (SEGMENTS - 1));
          return <View key={i} style={{ flex: 1, backgroundColor: `rgb(${r},${g},${b})` }} />;
        })}
      </View>
      <Text style={[typography.bodySmall, { color: colors.textMuted, fontSize: 13, marginLeft: 8 }]}>
        {max.toFixed(1)}°C
      </Text>
    </View>
  );
}

/**
 * Barn-mic listen/mute control. Audio is the ESP32-S3 mic — a DIFFERENT source
 * from the camera's own track (kept separate on purpose).
 *
 * Web: one never-ending 16 kHz mono PCM response, scheduled on the shared
 * PiClock at `capture + lag` — the same lag the thermal and CCTV panels show,
 * so sound and image present the same barn moment. (The old web path fetched
 * one 3-second WAV, played it, then fetched the next; every boundary contained
 * a fetch gap — the audible "pause".) Native: the chunked WAV loop, unchanged.
 */
function BarnMicToggle({ base, healthy }: { base: string | null; healthy: boolean }) {
  const { colors, spacing, radius, typography } = useTheme();
  const [on, setOn] = useState(false);
  const [status, setStatus] = useState<SoundStatus>('idle');
  const [reason, setReason] = useState<string | null>(null);
  const [streamState, setStreamState] = useState<PcmStreamState | null>(null);
  const [streamDetail, setStreamDetail] = useState<string | null>(null);
  const stopRef = useRef<(() => void) | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const stop = () => {
    stopRef.current?.();
    stopRef.current = null;
    abortRef.current?.abort();
    abortRef.current = null;
    setOn(false);
    setStatus('idle');
    setReason(null);
    setStreamState(null);
    setStreamDetail(null);
  };

  useEffect(() => () => stopRef.current?.(), []);

  const start = () => {
    if (!base || !healthy) return;
    // Web: play the never-ending PCM stream, scheduled on the shared PiClock
    // at `capture + lag`. Same lag as the thermal and CCTV panels, so the
    // sound and the images present the same moment of the barn.
    if (Platform.OS === 'web' && isPcmStreamSupported()) {
      setOn(true);
      setStatus('starting');
      setReason(null);
      setStreamState('connecting');
      setStreamDetail(null);
      try {
        const handle = startPcmStream({
          url: piEspStreamUrl(base),
          onState: (state, detail) => {
            setStreamState(state);
            setStreamDetail(detail ?? null);
          },
        });
        stopRef.current = () => {
          handle.stop();
          // Listening over: reset the shared lag to its default so a later
          // session does not stay inflated by an old transit spike.
          piClock.releaseLag();
        };
      } catch (e) {
        setOn(false);
        setStreamState(null);
        setReason(e instanceof Error ? e.message : String(e));
        setStatus('noaudio');
      }
      return;
    }
    let cancelled = false;
    let current: HTMLAudioElement | null = null;
    // Unlock an audio element NOW, while this click is still the active user
    // gesture. The first capture takes seconds, and mobile browsers refuse a
    // play() that happens after the gesture has expired.
    const unlocked = unlockAudioElement();
    // Aborts the in-flight capture request when the user mutes, so the
    // request (and the Pi-side capture it triggered) is not left running.
    const controller = new AbortController();
    abortRef.current = controller;
    // Resolver for the in-flight playback promise. pause() fires neither
    // 'ended' nor 'error', so without this the promise would never settle on
    // mute/unmount: the chunk's object URL would leak and the loop would
    // strand itself.
    let settle: (() => void) | null = null;
    const loop = async () => {
      while (!cancelled) {
        const secondsHint = 3;
        const result = await fetchPiAudioChunk(base, secondsHint, controller.signal);
        const url = result.url;
        if (cancelled) {
          if (url) {
            try {
              URL.revokeObjectURL(url);
            } catch {
              /* ignore */
            }
          }
          return;
        }
        if (!url) {
          // The bridge answered, but with no audio (mic offline). Say so
          // instead of spinning on "Starting…" forever.
          setReason(result.reason);
          setStatus('noaudio');
          await new Promise((r) => setTimeout(r, 5000));
          continue;
        }
        if (Platform.OS !== 'web') {
          // Native: expo-audio downloads and plays the capture. The status
          // follows the real outcome — never set optimistically.
          setStatus('waiting');
          const failure = await playRemoteWav(url, controller.signal, secondsHint);
          if (cancelled) return;
          if (failure) {
            setReason(failure);
            setStatus('noaudio');
            await new Promise((r) => setTimeout(r, 5000));
          }
          continue;
        }
        await new Promise<void>((resolve) => {
          const done = () => {
            settle = null;
            resolve();
          };
          settle = done;
          try {
            // Reuse the gesture-unlocked element when available, so the play()
            // below is permitted even though the gesture has since expired.
            const el = unlocked ?? new Audio();
            el.setAttribute('playsinline', '');
            // Detach whatever the previous chunk — or the silent unlock clip —
            // left behind. A stale 'ended' arriving after we attach our handler
            // would settle this chunk's promise immediately, and the loop would
            // then revoke the object URL while the real audio was still
            // loading: the element sits at readyState 0 and nothing is heard.
            el.onended = null;
            el.onerror = null;
            el.onpause = null;
            // Point the element (possibly the gesture-unlocked one, still
            // carrying the silent placeholder) at the real capture, and make it
            // load that source.
            el.src = url;
            try {
              el.load();
            } catch {
              /* ignore — play() will report honestly if the source is unusable */
            }
            current = el;
            // Only events from THIS chunk may settle its promise: 'started'
            // flips when play() actually resolves for this source.
            let started = false;
            el.onended = () => {
              if (started) done();
            };
            el.onerror = () => {
              if (started) done();
            };
            // A pause we did NOT ask for (audio-focus loss, interruption) must
            // not leave a chunk half-alive: silence it for good, then let the
            // loop move on. Otherwise the next fetch could overlap with a
            // still-audible chunk. A deliberate stop (cancelled) just settles.
            el.onpause = () => {
              if (!cancelled && started) {
                try {
                  el.pause();
                  el.removeAttribute('src');
                  el.load();
                } catch {
                  /* ignore */
                }
              }
              // Settle on a real interruption (started) or a user stop
              // (cancelled). A pause that arrives while this chunk is still
              // loading is load noise and must NOT advance the loop.
              if (started || cancelled) done();
            };
            // Claim "playing" only once the browser actually started playback.
            // Setting it optimistically would flash "Playing…" for audio that
            // was blocked (autoplay policy) or never started.
            void el
              .play()
              .then(() => {
                started = true;
                if (!cancelled) setStatus('playing');
              })
              .catch(done);
          } catch {
            done();
          }
        });
        current = null;
        try {
          URL.revokeObjectURL(url);
        } catch {
          /* ignore */
        }
        if (!cancelled) setStatus('waiting');
      }
    };
    stopRef.current = () => {
      cancelled = true;
      // Settle the pending playback promise so the loop can exit and revoke
      // the chunk URL it is holding.
      try {
        settle?.();
      } catch {
        /* ignore */
      }
      try {
        current?.pause();
      } catch {
        /* ignore */
      }
      try {
        controller.abort();
      } catch {
        /* ignore */
      }
    };
    setOn(true);
    setStatus('starting');
    void loop();
  };

  // While listening the button must stay tappable — a stale/unhealthy mic
  // must never lock the user out of their own Mute control.
  const disabled = !healthy && !on;
  // Copy for the web streaming path; null when the chunked path (native) is
  // in use, so the two never fight over the same line.
  const streamSub =
    streamState === 'connecting'
      ? 'Connecting to the barn mic…'
      : streamState === 'live'
        ? streamDetail
          ? `Playing — ${streamDetail}`
          : 'Playing…'
        : streamState === 'reconnecting'
          ? streamDetail
            ? `Reconnecting — ${streamDetail.length > 60 ? `${streamDetail.slice(0, 57)}…` : streamDetail}`
            : 'Reconnecting…'
          : null;
  const sub = !healthy && !on
    ? 'No audio — mic stream stale'
    : on
        ? streamSub ??
          (status === 'playing'
            ? 'Playing…'
            : status === 'waiting'
              ? 'Listening…'
              : status === 'noaudio'
                ? reasonLine(reason, 'mic')
                : 'Starting…')
        : 'Muted — tap to listen';

  return (
    <View style={{ flexDirection: 'row', alignItems: 'center' }}>
      <View style={{ flex: 1, marginRight: spacing.md }}>
        <Text style={[typography.h2, { color: colors.textPrimary, fontSize: 16 }]}>Barn mic (ESP32-S3)</Text>
        <Text style={[typography.bodySmall, { color: colors.textMuted, marginTop: 4, fontSize: 14 }]}>{sub}</Text>
      </View>
      <TouchableOpacity
        disabled={disabled}
        onPress={() => (on ? stop() : start())}
        accessibilityRole="button"
        accessibilityLabel="Toggle barn mic audio"
        accessibilityState={{ disabled, selected: on }}
        style={{
          paddingHorizontal: 16,
          paddingVertical: 10,
          minHeight: 44,
          borderRadius: radius.md,
          backgroundColor: on ? colors.accent : colors.surfaceVariant,
          opacity: disabled ? 0.55 : 1,
          justifyContent: 'center',
        }}
      >
        <Text style={[typography.body, { color: on ? colors.onAccent : colors.textPrimary, fontWeight: '600' }]}>
          {on ? 'Mute' : 'Listen'}
        </Text>
      </TouchableOpacity>
    </View>
  );
}

/**
 * Camera-audio listen/mute control. Audio is the Tapo camera's OWN track — a
 * DIFFERENT source from the ESP32-S3 barn mic (kept separate on purpose).
 * Captured on the Pi with ffmpeg from the camera's RTSP stream2 (SD profile)
 * and transcoded to WAV there, so it works with the laptop off. Chunks are
 * ~4 s. When the camera is unreachable the Pi answers 503 and this shows an
 * honest "no camera audio" state instead of a silent Listen button.
 */
function CameraSoundToggle({ base, cameraLive, audioEnabled, audioHintText }: { base: string | null; cameraLive: boolean; audioEnabled: boolean; audioHintText: string }) {
  const { colors, spacing, radius, typography } = useTheme();
  const [on, setOn] = useState(false);
  const [status, setStatus] = useState<SoundStatus>('idle');
  const [reason, setReason] = useState<string | null>(null);
  const stopRef = useRef<(() => void) | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const stop = () => {
    stopRef.current?.();
    stopRef.current = null;
    abortRef.current?.abort();
    abortRef.current = null;
    setOn(false);
    setStatus('idle');
    setReason(null);
  };

  useEffect(() => () => stopRef.current?.(), []);

  const start = () => {
    if (!base) return;
    let cancelled = false;
    let current: HTMLAudioElement | null = null;
    // Unlock during the gesture — the capture takes seconds, and mobile
    // browsers refuse a play() issued after the gesture has expired.
    const unlocked = unlockAudioElement();
    // Aborts the in-flight capture request on mute so the request (and the
    // Pi-side ffmpeg capture it triggered) is not left running.
    const controller = new AbortController();
    abortRef.current = controller;
    // See BarnMicToggle: pause() fires neither 'ended' nor 'error', so the
    // pending playback promise must be settled explicitly on mute/unmount.
    let settle: (() => void) | null = null;
    const loop = async () => {
      while (!cancelled) {
        const secondsHint = 4;
        const result = await fetchPiCameraAudio(base, secondsHint, controller.signal);
        const url = result.url;
        if (cancelled) {
          if (url) {
            try {
              URL.revokeObjectURL(url);
            } catch {
              /* ignore */
            }
          }
          return;
        }
        if (!url) {
          // The Pi returned no WAV (camera offline / unreachable / busy). Say
          // so instead of pretending we are about to play something.
          setReason(result.reason);
          setStatus('noaudio');
          await new Promise((r) => setTimeout(r, 5000));
          continue;
        }
        if (Platform.OS !== 'web') {
          // Native: expo-audio downloads and plays the capture. The status
          // follows the real outcome — never set optimistically.
          setStatus('waiting');
          const failure = await playRemoteWav(url, controller.signal, secondsHint);
          if (cancelled) return;
          if (failure) {
            setReason(failure);
            setStatus('noaudio');
            await new Promise((r) => setTimeout(r, 5000));
          }
          continue;
        }
        await new Promise<void>((resolve) => {
          const done = () => {
            settle = null;
            resolve();
          };
          settle = done;
          try {
            // Reuse the gesture-unlocked element when available, so the play()
            // below is permitted even though the gesture has since expired.
            const el = unlocked ?? new Audio();
            el.setAttribute('playsinline', '');
            // Detach whatever the previous chunk — or the silent unlock clip —
            // left behind. A stale 'ended' arriving after we attach our handler
            // would settle this chunk's promise immediately, and the loop would
            // then revoke the object URL while the real audio was still
            // loading: the element sits at readyState 0 and nothing is heard.
            el.onended = null;
            el.onerror = null;
            el.onpause = null;
            // Point the element (possibly the gesture-unlocked one, still
            // carrying the silent placeholder) at the real capture, and make it
            // load that source.
            el.src = url;
            try {
              el.load();
            } catch {
              /* ignore — play() will report honestly if the source is unusable */
            }
            current = el;
            // Only events from THIS chunk may settle its promise: 'started'
            // flips when play() actually resolves for this source.
            let started = false;
            el.onended = () => {
              if (started) done();
            };
            el.onerror = () => {
              if (started) done();
            };
            // A pause we did NOT ask for (audio-focus loss, interruption) must
            // not leave a chunk half-alive: silence it for good, then let the
            // loop move on. Otherwise the next fetch could overlap with a
            // still-audible chunk. A deliberate stop (cancelled) just settles.
            el.onpause = () => {
              if (!cancelled && started) {
                try {
                  el.pause();
                  el.removeAttribute('src');
                  el.load();
                } catch {
                  /* ignore */
                }
              }
              // Settle on a real interruption (started) or a user stop
              // (cancelled). A pause that arrives while this chunk is still
              // loading is load noise and must NOT advance the loop.
              if (started || cancelled) done();
            };
            // Claim "playing" only once the browser actually started playback.
            // Setting it optimistically would flash "Playing…" for audio that
            // was blocked (autoplay policy) or never started.
            void el
              .play()
              .then(() => {
                started = true;
                if (!cancelled) setStatus('playing');
              })
              .catch(done);
          } catch {
            done();
          }
        });
        current = null;
        try {
          URL.revokeObjectURL(url);
        } catch {
          /* ignore */
        }
        if (!cancelled) setStatus('waiting');
      }
    };
    stopRef.current = () => {
      cancelled = true;
      // Settle the pending playback promise so the loop can exit and revoke
      // the chunk URL it is holding.
      try {
        settle?.();
      } catch {
        /* ignore */
      }
      try {
        current?.pause();
      } catch {
        /* ignore */
      }
      try {
        controller.abort();
      } catch {
        /* ignore */
      }
    };
    setOn(true);
    setStatus('starting');
    void loop();
  };

  // Keep Mute tappable even if the bridge/base disappears mid-listen.
  const disabled = !on && (!base || !audioEnabled);
  const sub = !audioEnabled && !on
    ? audioHintText
    : !base && !on
      ? 'No bridge — camera audio needs the proxy'
      : on
        ? status === 'playing'
          ? 'Playing…'
          : status === 'waiting'
            ? 'Listening…'
            : status === 'noaudio'
              ? reasonLine(reason, 'camera')
              : 'Starting…'
        : cameraLive
          ? 'Muted — tap to listen'
          : 'Muted — no recent camera frame';

  return (
    <View style={{ flexDirection: 'row', alignItems: 'center' }}>
      <View style={{ flex: 1, marginRight: spacing.md }}>
        <Text style={[typography.h2, { color: colors.textPrimary, fontSize: 16 }]}>Camera sound (Tapo)</Text>
        <Text style={[typography.bodySmall, { color: colors.textMuted, marginTop: 4, fontSize: 14 }]}>{sub}</Text>
      </View>
      <TouchableOpacity
        disabled={disabled}
        onPress={() => (on ? stop() : start())}
        accessibilityRole="button"
        accessibilityLabel="Toggle camera audio"
        accessibilityState={{ disabled, selected: on }}
        style={{
          paddingHorizontal: 16,
          paddingVertical: 10,
          minHeight: 44,
          borderRadius: radius.md,
          backgroundColor: on ? colors.accent : colors.surfaceVariant,
          opacity: disabled ? 0.55 : 1,
          justifyContent: 'center',
        }}
      >
        <Text style={[typography.body, { color: on ? colors.onAccent : colors.textPrimary, fontWeight: '600' }]}>
          {on ? 'Mute' : 'Listen'}
        </Text>
      </TouchableOpacity>
    </View>
  );
}

export function LiveThermalPanel({ pi }: { pi: PiThermalSnapshot }) {
  const { colors, spacing, radius, typography } = useTheme();
  const tier = useBreakpoint();
  const isDesktop = tier === 'expanded';
  const [cctvMode, setCctvMode] = useState<CctvMode>('video');

  // Everything on this card is shown at ONE shared delay — `piClock.lagMs` —
  // so the thermal frame, the camera frame and the mic audio all present the
  // same barn moment ("delayed together"). The displayed frame is the newest
  // one the Pi captured at least `lag` ago. Until the clock has enough
  // observations to mean anything, show the newest frame and say "aligning…"
  // rather than pretend to be in sync.
  const nowPi = usePiNow();
  const alignedFrame = pickAligned(pi.frames, nowPi, piClock.lagMs);
  const liveFrame = pi.live ? (alignedFrame ?? pi.frame) : null;
  const pb = pi.pbStats;
  const pbMode = !liveFrame && pi.pbFresh && !!pb;
  const staleStats = !liveFrame && !pbMode && !!pb;
  const statsLive = !!liveFrame || !!pb || false;

  const viewSize = isDesktop ? 720 : tier === 'medium' ? 480 : 340;
  const canvasHeight = Math.round(viewSize * 0.75);

  const chipFor = (verdict: string | undefined): Chip => {
    const v = (verdict || '').toUpperCase();
    const text = screeningLabel(verdict);
    if (/FEVER|ALERT|CRITICAL|HIGH/.test(v)) return { text, fg: colors.alert, bg: colors.alertSoft };
    if (/OUT_OF_BAND|WATCH|ELEVATED|WARN/.test(v)) return { text, fg: colors.watch, bg: colors.watchSoft };
    if (/NORMAL|OK|HEALTHY/.test(v)) return { text, fg: colors.healthy, bg: colors.healthySoft };
    return { text, fg: colors.info, bg: colors.infoSoft };
  };

  // A console that ANSWERED with an error (pi-error:…, frame-too-small:…) is
  // online. Calling that "OFFLINE" blamed the network for a sensor fault.
  const consoleAnswered = !!pi.frameError && !/^(fetch-failed|no-base)$/.test(pi.frameError);
  const sourceChip: Chip = liveFrame
    ? { text: '● LIVE — pi-thermal-01 · MLX90640 32×24', fg: colors.healthy, bg: colors.healthySoft }
    : pbMode
      ? { text: '● LIVE STATS', fg: colors.info, bg: colors.infoSoft }
      : staleStats
        ? consoleAnswered
          ? { text: `● CONSOLE ONLINE — no frame · last reading ${agoLabel(pb?.timestamp, pi.now)}`, fg: colors.watch, bg: colors.watchSoft }
          : { text: `● OFFLINE — last reading ${agoLabel(pb?.timestamp, pi.now)}`, fg: colors.watch, bg: colors.watchSoft }
        : consoleAnswered
          ? { text: '● CONSOLE ONLINE — no frame', fg: colors.watch, bg: colors.watchSoft }
          : { text: '● OFFLINE — barn unreachable', fg: colors.textSecondary, bg: colors.surfaceVariant };

  // Tier-2 fallback must use the real pen temperature. The thermal guard
  // zeroes `temperature`/`bodyTemp`, so preferring `bodyTemp` here printed a
  // fabricated "0.00°C" whenever PocketBase was the only source. Both fields
  // reach here already normalised to a positive value or undefined.
  const center = liveFrame ? liveFrame.center : pb?.center ?? pb?.bodyTemp;
  const min = liveFrame ? liveFrame.min : pb?.min;
  const max = liveFrame ? liveFrame.max : pb?.max;
  const avg = liveFrame ? liveFrame.avg : pb?.avg;
  const amb = liveFrame ? liveFrame.ambient : pb?.ambient;
  const verdict = liveFrame ? liveFrame.verdict : pb?.verdict;

  const ambient = pi.ambient;
  const esp = pi.esp;
  // Defense edition (EXPO_PUBLIC_ENABLE_CCTV=0): never poll the camera.
  const cctv = usePiCctv(CCTV_ENABLED && cctvMode !== 'off' ? pi.base : null);
  const cctvState = cctvStatus({ mode: cctvMode, live: cctv.live, base: pi.base });
  // The camera frame that belongs to the shared delay, so CCTV shows the same
  // moment as the thermal frame and the audio. Falls back to the newest frame
  // until the clock is ready.
  const cctvAligned = pickAligned(cctv.frames, nowPi, piClock.lagMs);
  const cctvUrl = cctvState.showFrame ? (cctvAligned?.url ?? cctv.frameUrl) : null;

  // ── Stage: real frame, or an honest placeholder. Never a fake image. ──
  const stageBlock = (
    <View style={[styles.stage, isDesktop && styles.stageDesktop]}>
      <View style={[styles.sourceBadge, { backgroundColor: sourceChip.bg, borderColor: colors.divider }]}>
        <Text style={[typography.label, { color: sourceChip.fg }]}>{sourceChip.text}</Text>
      </View>
      {liveFrame ? (
        <>
          <View
            style={[
              styles.alignBadge,
              alignedFrame
                ? { backgroundColor: colors.healthySoft, borderColor: colors.healthy }
                : { backgroundColor: colors.watchSoft, borderColor: colors.watch },
            ]}
          >
            <Text style={[typography.label, { color: alignedFrame ? colors.healthy : colors.watch }]}>
              {alignedFrame
                ? `In sync — all panels ≈${(piClock.lagMs / 1000).toFixed(1)} s behind live`
                : 'Aligning — settling the shared delay…'}
            </Text>
          </View>
          <ThermalLiveView liveFrame={liveFrame} width={viewSize} height={canvasHeight} isFullscreen />
          <LegendBar min={liveFrame.min} max={liveFrame.max} />
        </>
      ) : (
        <View
          style={[
            styles.placeholderCard,
            {
              backgroundColor: colors.surface,
              borderColor: colors.divider,
              borderRadius: radius.lg,
              padding: spacing.xl,
              width: viewSize,
              minHeight: Math.round(canvasHeight * 0.55),
            },
          ]}
        >
          <Text style={[typography.h2, { color: colors.textPrimary, fontSize: 16, textAlign: 'center' }]}>
            {pb
              ? 'No live frame'
              : pi.frameError
                ? 'No live thermal frame'
                : 'Barn offline — no live data'}
          </Text>
          {pi.frameError ? (
            <Text
              style={[typography.bodySmall, { color: colors.watch, textAlign: 'center', marginTop: spacing.sm, lineHeight: 20 }]}
            >
              {`Reason: ${explainThermalFrameError(pi.frameError)}.`}
            </Text>
          ) : null}
          <Text
            style={[typography.bodySmall, { color: colors.textSecondary, textAlign: 'center', marginTop: spacing.sm, lineHeight: 20 }]}
          >
            {pi.frameError?.startsWith('pi-error:')
              ? 'The Pi console is reachable; frames resume when its thermal sensor produces them again.'
              : pb
                ? 'Live frames resume automatically when the barn network is reachable.'
                : 'No frames from the Pi console and no recent readings. This screen retries automatically.'}
          </Text>
          {staleStats && pb ? (
            <Text style={[typography.bodySmall, { color: colors.textMuted, textAlign: 'center', marginTop: spacing.md }]}>
              {`Last known · ${agoLabel(pb.timestamp, pi.now)} · center ${fmtC(center)} · max ${fmtC(max)}`}
            </Text>
          ) : null}
        </View>
      )}
    </View>
  );

  const statsBlock = statsLive ? (
    <View style={{ paddingHorizontal: spacing.lg, marginTop: spacing.sm }}>
      <Text style={[typography.caption, { color: colors.textMuted, marginBottom: spacing.sm }]}>
        {liveFrame
          ? `LIVE READINGS — ${typeof liveFrame.fps === 'number' ? `${liveFrame.fps.toFixed(1)} FPS` : 'FPS unknown'} · FRAME ${liveFrame.frame ?? '—'}`
          : pbMode
            ? 'LATEST READINGS — POCKETBASE'
            : `LAST KNOWN READINGS — ${agoLabel(pb?.timestamp, pi.now)}`}
      </Text>
      <View style={styles.grid}>
        <StatCard
          label="Center (surface ROI)"
          value={fmtC(center)}
          chip={chipFor(verdict)}
          sub={verdict ? 'Surface estimate — not a fever diagnosis' : undefined}
        />
        <StatCard
          label="Minimum"
          value={fmtC(min)}
          sub={liveFrame ? `x=${liveFrame.minX}, y=${liveFrame.minY}` : undefined}
        />
        <StatCard
          label="Maximum"
          value={fmtC(max)}
          sub={liveFrame ? `x=${liveFrame.maxX}, y=${liveFrame.maxY}` : undefined}
        />
        <StatCard label="Average" value={fmtC(avg)} />
        <StatCard label="Ambient (MLX)" value={fmtC(amb)} />
        {!liveFrame && pb?.hotspot !== undefined ? <StatCard label="Hotspot" value={fmtC(pb.hotspot)} /> : null}
      </View>
    </View>
  ) : null;

  // Ambient freshness: badge + age + source. Handles both the 2026-12-18
  // labelled payload and older consoles (flat keys only) without crashing.
  const ambientView = ambient ? ambientFreshnessView(ambient) : null;
  const ambientTone = (tone: AmbientTone): { fg: string; bg: string } => {
    switch (tone) {
      case 'live': return { fg: colors.healthy, bg: colors.healthySoft };
      case 'stale':
      case 'retained': return { fg: colors.watch, bg: colors.watchSoft };
      case 'offline': return { fg: colors.alert, bg: colors.alertSoft };
      case 'nodata':
      default: return { fg: colors.textSecondary, bg: colors.surfaceVariant };
    }
  };

  const ambientBlock = ambientView ? (
    <View style={{ paddingHorizontal: spacing.lg, marginTop: spacing.xl }}>
      <Text style={[typography.caption, { color: colors.textMuted, marginBottom: spacing.sm }]}>
        BARN AMBIENT — SHT45 (ESP32-S3)
      </Text>
      <View
        accessibilityLabel={`Barn ambient ${ambientView.badge}. Temperature ${
          ambientView.temperature != null ? `${ambientView.temperature.toFixed(1)} degrees Celsius` : 'unavailable'
        }, humidity ${
          ambientView.humidity != null ? `${ambientView.humidity.toFixed(1)} percent` : 'unavailable'
        }. ${ambientView.summary}`}
        style={[
          styles.wideCard,
          { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.lg, padding: spacing.md },
        ]}
      >
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.sm }}>
          <View
            style={{
              backgroundColor: ambientTone(ambientView.tone).bg,
              borderRadius: radius.pill,
              paddingHorizontal: 9,
              paddingVertical: 3,
            }}
          >
            <Text style={[typography.label, { color: ambientTone(ambientView.tone).fg }]}>
              {ambientView.badge}
            </Text>
          </View>
          <Text style={[typography.bodySmall, { color: colors.textMuted, fontSize: 14 }]}>
            {ambientView.ageLabel}
          </Text>
        </View>
        <View style={{ flexDirection: 'row', marginTop: spacing.sm }}>
          <View style={{ flex: 1 }}>
            <Text style={[
              typography.stat,
              { color: colors.textPrimary, fontSize: 22,
                opacity: ambientView.live ? 1 : 0.65,   // dim when not live
              }]}>
              {fmtC(ambientView.temperature)}
            </Text>
            <Text style={[typography.caption, { color: colors.textMuted, marginTop: 2 }]}>BARN TEMP</Text>
          </View>
          <View style={{ flex: 1 }}>
            <Text style={[
              typography.stat,
              { color: colors.textPrimary, fontSize: 22,
                opacity: ambientView.live ? 1 : 0.65,   // dim when not live
              }]}>
              {ambientView.humidity != null ? `${ambientView.humidity.toFixed(1)}%` : '—'}
            </Text>
            <Text style={[typography.caption, { color: colors.textMuted, marginTop: 2 }]}>HUMIDITY</Text>
          </View>
        </View>
        <Text style={[typography.bodySmall, { color: colors.textMuted, marginTop: spacing.sm, fontSize: 14 }]}>
          {ambientView.summary}
        </Text>
      </View>
    </View>
  ) : null;

  const micBlock = esp ? (
    <View style={{ paddingHorizontal: spacing.lg, marginTop: spacing.xl }}>
      <Text style={[typography.caption, { color: colors.textMuted, marginBottom: spacing.sm }]}>
        MIC — ESP32-S3 BARN MIC
      </Text>
      <View
        style={[
          styles.wideCard,
          { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.lg, padding: spacing.md },
        ]}
      >
        <Text style={[typography.h2, { color: colors.textPrimary, fontSize: 16 }]}>
          {esp.connected
            ? 'Streaming'
            : esp.socket
              ? esp.stale
                ? 'Socket open — no data (stale)'
                : 'Socket open — waiting'
              : 'Disconnected'}
        </Text>
        <Text style={[typography.bodySmall, { color: colors.textMuted, marginTop: spacing.sm, fontSize: 14 }]}>
          {`${esp.rate ?? '—'} Hz · ${esp.channels ?? '—'} ch · peer ${esp.peer ?? '—'}`}
        </Text>
        {typeof esp.nonzeroPct === 'number' ? (
          <Text style={[typography.bodySmall, { color: colors.textMuted, marginTop: 2, fontSize: 14 }]}>
            {`signal ${Number(esp.nonzeroPct).toFixed(1)}% nonzero`}
          </Text>
        ) : null}
      </View>
    </View>
  ) : null;

  const cctvBlock = !CCTV_ENABLED ? null : (
    <View style={{ paddingHorizontal: spacing.lg, marginTop: spacing.xl }}>
      <Text style={[typography.caption, { color: colors.textMuted, marginBottom: spacing.sm }]}>
        CCTV — TAPO CAMERA
      </Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, marginBottom: spacing.sm }}>
        {(['off', 'video', 'video_audio'] as const).map((mode) => {
          const active = mode === cctvMode;
          const label = mode === 'off' ? 'OFF' : mode === 'video' ? 'VIDEO' : 'VIDEO + AUDIO';
          return (
            <TouchableOpacity
              key={mode}
              onPress={() => setCctvMode(resolveCctvMode(mode))}
              accessibilityRole="button"
              accessibilityLabel={`CCTV mode ${label}`}
              accessibilityState={{ selected: active }}
              style={{
                minHeight: 44,
                minWidth: 84,
                borderRadius: radius.pill,
                borderWidth: 1,
                borderColor: active ? colors.healthy : colors.divider,
                backgroundColor: active ? colors.healthySoft : colors.surface,
                alignItems: 'center',
                justifyContent: 'center',
                paddingHorizontal: spacing.md,
              }}
            >
              <Text style={[typography.label, { color: active ? colors.healthy : colors.textSecondary }]}>{label}</Text>
            </TouchableOpacity>
          );
        })}
      </View>
      <View
        style={[
          styles.wideCard,
          { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.lg, padding: spacing.md },
        ]}
      >
        {cctvUrl ? (
          <Image
            key={cctvUrl.slice(-24)}
            source={{ uri: cctvUrl }}
            style={{ width: '100%', aspectRatio: 16 / 9, borderRadius: radius.md, backgroundColor: colors.bg }}
            resizeMode="cover"
            accessibilityLabel="CCTV camera frame"
          />
        ) : (
          <View
            style={{
              width: '100%',
              aspectRatio: 16 / 9,
              borderRadius: radius.md,
              alignItems: 'center',
              justifyContent: 'center',
              backgroundColor: colors.bg,
              padding: spacing.md,
            }}
          >
            <Text style={[typography.bodySmall, { color: colors.textMuted, textAlign: 'center' }]}>
              {cctvMode === 'off' ? 'CCTV OFF' : cctvState.showFrame ? 'CONNECTING…' : 'NO FRAME YET'}
            </Text>
          </View>
        )}
        <Text style={[typography.bodySmall, { color: colors.textMuted, marginTop: spacing.sm, fontSize: 14 }]}>
          {cctvState.showFrame ? cctvState.label : 'CCTV OFF'}
        </Text>
        {cctvState.showFrame ? (
          <Text style={[typography.bodySmall, { color: colors.textMuted, marginTop: 2, fontSize: 14 }]}>
            {cctvState.reason}
          </Text>
        ) : null}
      </View>
    </View>
  );

  const soundBlock = (
    <View style={{ paddingHorizontal: spacing.lg, marginTop: spacing.xl }}>
      <Text style={[typography.caption, { color: colors.textMuted, marginBottom: spacing.sm }]}>SOUND</Text>
      <View
        style={[
          styles.wideCard,
          { backgroundColor: colors.surface, borderColor: colors.divider, borderRadius: radius.lg, padding: spacing.md },
        ]}
      >
        <BarnMicToggle base={pi.base} healthy={!!esp && esp.socket && !esp.stale} />
        {CCTV_ENABLED ? (
          <>
            <View style={{ height: StyleSheet.hairlineWidth, backgroundColor: colors.divider, marginVertical: spacing.md }} />
            <CameraSoundToggle
              base={pi.base}
              cameraLive={cctv.live}
              audioEnabled={cctvState.audioAvailable}
              audioHintText={audioHint(cctvState)}
            />
          </>
        ) : null}
      </View>
    </View>
  );

  // Two columns on desktop only when there is side content to show; otherwise
  // a centered single column — never a lopsided empty half.
  const useTwoColumns = isDesktop && !!(statsBlock || ambientBlock || micBlock || cctvBlock || soundBlock);

  if (useTwoColumns) {
    return (
      <View style={[styles.desktopRow, { paddingHorizontal: spacing.xl }]}>
        <View style={styles.desktopMain}>{stageBlock}</View>
        <View style={[styles.desktopSide, { borderColor: colors.divider }]}>
          {statsBlock}
          {ambientBlock}
          {micBlock}
          <CoughClassifierCard />
          {cctvBlock}
          {soundBlock}
        </View>
      </View>
    );
  }

  return (
    <>
      {stageBlock}
      {statsBlock}
      {ambientBlock}
      {micBlock}
      <CoughClassifierCard />
      {cctvBlock}
      {soundBlock}
    </>
  );
}

const styles = StyleSheet.create({
  stage: { alignItems: 'center', paddingHorizontal: 16, paddingTop: 16, paddingBottom: 8 },
  stageDesktop: { paddingTop: 24, paddingBottom: 0, paddingHorizontal: 0 },
  desktopRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 24, marginTop: 16 },
  desktopMain: { flex: 1.4, alignItems: 'center' },
  desktopSide: { flex: 1, maxWidth: 480, paddingTop: 46 },
  sourceBadge: { borderWidth: 1, borderRadius: 10, paddingHorizontal: 14, paddingVertical: 8, marginBottom: 12 },
  alignBadge: { borderWidth: StyleSheet.hairlineWidth, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 6, marginBottom: 12 },
  placeholderCard: { borderWidth: StyleSheet.hairlineWidth, alignItems: 'center', justifyContent: 'center' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  statCard: { flexGrow: 1, flexBasis: '46%', minWidth: 150, borderWidth: StyleSheet.hairlineWidth },
  wideCard: { borderWidth: StyleSheet.hairlineWidth },
});
