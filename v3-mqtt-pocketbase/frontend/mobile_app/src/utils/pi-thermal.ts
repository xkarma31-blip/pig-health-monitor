/**
 * PigPulse Pi thermal-console client.
 *
 * The Pi serves its live MLX90640 console on HTTPS :8080:
 *   /data        → frame + stats (768 pixels, min/max/avg/center/hotspot…)
 *   /ambient     → SHT45 barn temp/humidity + ingest state
 *   /esp/status  → ESP32-S3 barn-mic socket state
 *
 * Base-URL resolution order (native):
 *   1. EXPO_PUBLIC_PI_THERMAL_URL — explicit override (bench / power users)
 *   2. derived from the SAME selected PocketBase source → https://<host>:8080
 *      (a phone on the PigPulse WiFi has the Pi's LAN IP saved as its PB URL)
 *   3. null → no live fetch; callers show an explicit no-frame state.
 * There is NO implicit hosted bridge: native never calls the Vercel deployment.
 * Web is always same-origin (`/api/pi`) — a stale saved native host is ignored.
 */

import { Platform } from 'react-native';
import { loadFarmerSetup } from './setupStore';
import { chooseNativeSource, chooseThermalSource, type SourceDecision } from './source-policy';
import { PB_HOTSPOT_URL, resolveSelectedSource, setAccessConfig } from './pocketbase';

export interface PiFrameData {
  ok?: boolean;
  /** Present when `ok === false`: the console's own failure reason. */
  error?: string;
  /** Operator-facing diagnostic detail when the sensor read failed. */
  diag?: Record<string, unknown>;
  frame?: number;
  fps?: number;
  readMs?: number;
  min: number;
  max: number;
  avg: number;
  center: number;
  center4?: number;
  /** Alias the console also publishes (snake_case on the wire). */
  center_compensated?: number;
  centerCompensated?: number;
  hotspot: number;
  hotspotX: number;
  hotspotY: number;
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
  ambient: number;
  verdict: string;
  alerts?: number;
  pixels: number[];
  /** Pi-clock epoch ms when the frame was produced (absent on older consoles). */
  ts?: number;
}

export interface PiAmbientInfo {
  value: number | null;
  ageS: number | null;
  state: string;
  source: string;
  isLive: boolean;
}

export interface PiAmbientFreshness {
  state: string;
  stateReason: string | null;
  ageS: number | null;
  live: boolean;
  source: string;
  updatedAtMs: number | null;
  thresholds?: { liveS: number; offlineS: number };
}

/**
 * `/ambient` payload. The 2026-12-18 freshness contract adds the labelled
 * `*Info` objects + top-level `freshness` block and nulls the legacy flat
 * keys when not live. Older consoles omit them — every new field is optional
 * so the app renders both shapes honestly (see utils/ambient-freshness.ts).
 */
export interface PiAmbientData {
  ok?: boolean;
  isLive?: boolean;
  state?: string;
  device?: string;
  micOnline?: boolean;
  temperature?: number | null;      // LEGACY flat key: null when not live
  humidity?: number | null;         // LEGACY flat key: null when not live
  thi?: number | null;
  thiClass?: string | null;
  ageS?: number | null;
  ambientAgeS?: number | null;
  mqttConnected?: boolean;

  // Labelled objects — source of truth for stale-aware rendering.
  temperatureInfo?: PiAmbientInfo;
  humidityInfo?: PiAmbientInfo;
  thiInfo?: PiAmbientInfo;

  // Top-level freshness block.
  freshness?: PiAmbientFreshness;
}

export interface PiEspStatus {
  connected: boolean;
  socket: boolean;
  stale: boolean;
  peer?: string;
  rate?: number;
  channels?: number;
  signal?: boolean;
  nonzeroPct?: number;
  bytes?: number;
  uptimeS?: number;
}

/** Explicit console URL from the build environment, when present. */
export function piBaseFromEnv(): string | null {
  const env = process.env.EXPO_PUBLIC_PI_THERMAL_URL;
  return env ? env.replace(/\/+$/, '') : null;
}

/**
 * Resolve the Pi console base URL. Parsing/derivation lives in source-policy.ts
 * (hand-rolled, bracket-aware — not `new URL`, which Hermes has shipped as a
 * partial shim). The console is derived from the SAME selected PocketBase
 * source, so data and thermal can never point at different boxes.
 *
 * The persisted farmer setup is preferred (and validated) over the in-memory
 * configuredServer because the realtime hook calls setConfiguredServer only
 * after an async dynamic import — at cold start the persisted value is the one
 * that has actually been read.
 *
 * Web is always same-origin (`/api/pi`): a stale saved native host or a
 * cross-origin override is refused. Native returns null when nothing is
 * usable — never the hosted bridge.
 */
export async function resolvePiBase(): Promise<string | null> {
  let pbDecision: SourceDecision | null = null;
  try {
    const setup = await loadFarmerSetup();
    setAccessConfig(setup.accessMode, setup.remotePbUrl, setup.lanPbUrl);
    if (setup.pbUrl) {
      pbDecision = chooseNativeSource({ saved: setup.pbUrl, build: '', piDefault: PB_HOTSPOT_URL });
    }
  } catch {
    /* fall through to the in-memory selected source */
  }
  return chooseThermalSource({
    isWeb: Platform.OS === 'web',
    explicitOverride: piBaseFromEnv(),
    pbDecision: pbDecision ?? resolveSelectedSource(),
  }).base;
}

/**
 * True when `base` addresses the single-path same-origin bridge rather than a
 * LAN console. The bridge is one platform function: /api/pi?ep=<endpoint>,
 * while a LAN console serves plain subpaths (/data, /cctv, …). Only the web
 * base ('/api/pi') resolves here now — native derives a LAN console host.
 */
function isBridgeBase(base: string): boolean {
  return base === '/api/pi' || base.endsWith('/api/pi');
}

/** GET JSON from the console; null on any failure (timeout, TLS, CORS, 4xx). */
export async function fetchPiJson<T>(base: string, path: string, timeoutMs = 4000): Promise<T | null> {
  // The deployed bridge is single-path (platform functions match one exact
  // path): /api/pi?ep=<endpoint>&ts=… — LAN bases use plain subpaths.
  let url = `${base}${path}`;
  if (isBridgeBase(base)) {
    const [p, q] = path.split('?');
    const ep = p.replace(/^\//, '');
    url = `${base}?ep=${encodeURIComponent(ep)}${q ? `&${q}` : ''}`;
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

async function blobToRenderable(blob: Blob): Promise<string> {
  // Data URLs on BOTH web and native. Blob object URLs can be revoked while
  // still displayed (the frame buffer evicts old frames, and the panel shows
  // a clock-aligned older frame), which renders a gray box. Data URLs are
  // immutable strings — no revoke lifecycle, no gray frame. 6 KB JPEGs make
  // this cheap (~8.5 KB base64).
  return await new Promise<string>((resolve, reject) => {
    try {
      const r = new FileReader();
      r.onloadend = () => resolve(String(r.result || ''));
      r.onerror = () => reject(new Error('blob read failed'));
      r.readAsDataURL(blob);
    } catch (e) {
      reject(e);
    }
  });
}

/** One CCTV snapshot frame: a renderable URL plus its Pi-clock capture time. */
export interface PiFrameCapture {
  url: string;
  /**
   * Pi-clock epoch ms when the Pi captured the JPEG (from `X-Frame-Ts`), or
   * null when the response carried no stamp (older console, or a proxy that
   * does not expose the header).
   */
  ts: number | null;
  /** Client clock ms when the response reached this device. */
  at: number;
}

/** One CCTV snapshot frame (JPEG) with its capture time; null when unavailable. */
export async function fetchPiFrame(base: string, timeoutMs = 10_000): Promise<PiFrameCapture | null> {
  const url = isBridgeBase(base) ? `${base}?ep=cctv&snapshot=1` : `${base}/cctv?snapshot=1`;
  // A connection that is accepted but never answered (hung proxy, silently
  // dropped Wi-Fi) must not pin the caller's in-flight flag forever — the
  // CCTV poller skips every tick while a fetch is pending, so one hung fetch
  // used to stop CCTV permanently. Same pattern as fetchPiJson.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { headers: { Accept: 'image/jpeg' }, signal: controller.signal });
    if (!res.ok) return null;
    const blob = await res.blob();
    const renderable = await blobToRenderable(blob);
    // Arrival is measured AFTER the payload is in hand (not at request start):
    // the PiClock offset must under-estimate, and every later arrival
    // timestamp makes the estimate more conservative. See pi-clock.ts.
    const fetchAt = Date.now();
    const rawTs = Number(res.headers.get('x-frame-ts'));
    return {
      url: renderable,
      ts: Number.isFinite(rawTs) && rawTs > 0 ? rawTs : null,
      at: fetchAt,
    };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Continuous PCM stream URL for the barn mic (s16le, 16 kHz mono by default).
 * The web player schedules blocks from this one never-ending response; the
 * Pi closes it after a few idle seconds when the ESP mic is gone.
 */
export function piEspStreamUrl(base: string, rate = 16000): string {
  return isBridgeBase(base)
    ? `${base}?ep=${encodeURIComponent('esp/stream')}&rate=${rate}`
    : `${base}/esp/stream?rate=${rate}`;
}

/**
 * Outcome of an audio-chunk fetch.
 *
 * `url` is a blob URL for a playable WAV chunk, or null.
 * `reason` is the upstream's own plain-text explanation when there is no
 * audio ("ESP mic not connected - nothing to record", "camera audio busy -
 * another capture in progress", …) — passed through so the UI can say WHAT
 * is wrong instead of a generic "unreachable".
 */
export type PiAudioResult = { url: string | null; reason: string | null };

/**
 * Fetch one bounded WAV chunk. `signal` lets the caller abort an in-flight
 * capture when the user mutes, so the request is not left running.
 */
async function fetchAudioChunk(url: string, signal?: AbortSignal): Promise<PiAudioResult> {
  // React Native has no createObjectURL, so a blob cannot be produced there.
  // Hand the player the remote URL instead and let it fetch + decode; failures
  // are reported by the player, which can read the upstream's own reason.
  if (Platform.OS !== 'web') return { url, reason: null };
  try {
    const res = await fetch(url, { headers: { Accept: 'audio/wav' }, signal });
    if (!res.ok) {
      let reason = '';
      try {
        reason = (await res.text()).trim();
      } catch {
        /* ignore — the status alone is still honest */
      }
      return { url: null, reason: reason || `HTTP ${res.status}` };
    }
    const blob = await res.blob();
    return { url: URL.createObjectURL(blob), reason: null };
  } catch (e) {
    // An aborted request is a user action (mute/unmount), not a failure.
    if (signal?.aborted) return { url: null, reason: null };
    return { url: null, reason: e instanceof Error ? e.name : 'request failed' };
  }
}

/** Bounded WAV chunk from the barn mic (seconds 1–10); null when unavailable. */
export async function fetchPiAudioChunk(
  base: string,
  seconds = 3,
  signal?: AbortSignal,
): Promise<PiAudioResult> {
  const isBridge = isBridgeBase(base);
  const url =
    isBridge
      ? `${base}?ep=${encodeURIComponent('esp/record')}&seconds=${seconds}`
      : `${base}/esp/record?seconds=${seconds}`;
  return fetchAudioChunk(url, signal);
}

/** Bounded WAV chunk from the camera's own audio track (seconds 2–8); null when unavailable. */
export async function fetchPiCameraAudio(
  base: string,
  seconds = 4,
  signal?: AbortSignal,
): Promise<PiAudioResult> {
  const url =
    isBridgeBase(base)
      ? `${base}?ep=${encodeURIComponent('camera-audio')}&seconds=${seconds}`
      : `${base}/camera-audio?seconds=${seconds}`;
  return fetchAudioChunk(url, signal);
}
