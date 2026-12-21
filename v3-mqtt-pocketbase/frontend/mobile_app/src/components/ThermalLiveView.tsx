import React, { useEffect, useMemo, useRef } from 'react';
import { View, Text, StyleSheet, Dimensions, Platform } from 'react-native';
import { useTheme } from '../theme';
import Svg, { Rect } from 'react-native-svg';
import { ironRgb } from '../utils/thermal-palette';
import type { PiFrameData } from '../utils/pi-thermal';

/**
 * Thermal frame renderer for real sensor data only.
 *
 * Live frames arrive as `liveFrame` (Pi console, 768 temperature pixels) or as
 * a stored `base64Frame` (raw 8-bit thermal evidence attached to an alert).
 * When neither is present the component shows an explicit "no frame" state —
 * it never synthesises a placeholder scene that could be mistaken for a
 * reading.
 */

function decodeBase64(b64: string): Uint8Array {
  const sanitized = b64.replace(/[^A-Za-z0-9+/]/g, '');
  const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  const lookup = new Uint8Array(256);
  for (let i = 0; i < chars.length; i++) {
    lookup[chars.charCodeAt(i)] = i;
  }
  const len = sanitized.length;
  let bufferLength = Math.floor(len * 0.75);
  if (sanitized[len - 1] === '=') {
    bufferLength--;
    if (sanitized[len - 2] === '=') {
      bufferLength--;
    }
  }
  const bytes = new Uint8Array(bufferLength);
  let p = 0;
  for (let i = 0; i < len; i += 4) {
    const base641 = lookup[sanitized.charCodeAt(i)];
    const base642 = lookup[sanitized.charCodeAt(i + 1)];
    const base643 = lookup[sanitized.charCodeAt(i + 2)];
    const base644 = lookup[sanitized.charCodeAt(i + 3)];
    const bitmap = (base641 << 18) | (base642 << 12) | (base643 << 6) | base644;
    if (p < bufferLength) bytes[p++] = (bitmap >> 16) & 0xff;
    if (p < bufferLength) bytes[p++] = (bitmap >> 8) & 0xff;
    if (p < bufferLength) bytes[p++] = bitmap & 0xff;
  }
  return bytes;
}

interface ThermalLiveViewProps {
  base64Frame?: string;
  /** Latest Pi console frame (768 temperature pixels) — renders the live view. */
  liveFrame?: PiFrameData | null;
  width?: number;
  height?: number;
  isFullscreen?: boolean;
}

const ROWS = 24;
const COLS = 32;

function getHeatmapColor(value: number): string {
  if (value < 32) {
    return `rgb(0, 0, ${Math.floor((value / 32) * 128)})`;
  } else if (value < 96) {
    const r = Math.floor(((value - 32) / 64) * 128);
    const b = 128 + Math.floor(((value - 32) / 64) * 127);
    return `rgb(${r}, 0, ${b})`;
  } else if (value < 160) {
    const r = 128 + Math.floor(((value - 96) / 64) * 127);
    const g = Math.floor(((value - 96) / 64) * 128);
    const b = 255 - Math.floor(((value - 96) / 64) * 255);
    return `rgb(${r}, ${g}, ${b})`;
  } else if (value < 224) {
    const r = 255;
    const g = 128 + Math.floor(((value - 160) / 64) * 127);
    return `rgb(${r}, ${g}, 0)`;
  } else {
    const r = 255;
    const g = 255;
    const b = Math.floor(((value - 224) / 31) * 255);
    return `rgb(${r}, ${g}, ${b})`;
  }
}

const clampPx = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

/** HOT/COLD crosshair + label, positioned like the Pi console's markers. */
function ThermalMarker({ width, height, x, y, label, color }: {
  width: number; height: number; x: number; y: number; label: string; color: string;
}) {
  const px = (x / (COLS - 1)) * width;
  const py = (y / (ROWS - 1)) * height;
  const ring = 20;
  const labelLeft = clampPx(px + 12, 4, Math.max(4, width - 100));
  const labelTop = clampPx(py - 26, 4, Math.max(4, height - 20));
  return (
    <>
      <View
        pointerEvents="none"
        style={{
          position: 'absolute',
          left: px - ring / 2,
          top: py - ring / 2,
          width: ring,
          height: ring,
          borderRadius: ring / 2,
          borderWidth: 2,
          borderColor: color,
          opacity: 0.95,
        }}
      />
      <View pointerEvents="none" style={{ position: 'absolute', left: labelLeft, top: labelTop }}>
        <Text
          style={{
            color,
            fontWeight: '800',
            fontSize: 12,
            textShadowColor: 'rgba(0,0,0,0.9)',
            textShadowRadius: 4,
            textShadowOffset: { width: 0, height: 1 },
          }}
        >
          {label}
        </Text>
      </View>
    </>
  );
}

export function ThermalLiveView({
  base64Frame,
  liveFrame,
  width = Dimensions.get('window').width - 32,
  height = (width / COLS) * ROWS,
  isFullscreen = false,
}: ThermalLiveViewProps) {
  const canvasRef = useRef<any>(null); // Web-only canvas ref; guarded by Platform.OS === 'web'
  const { colors } = useTheme();

  const live = !!(liveFrame && Array.isArray(liveFrame.pixels) && liveFrame.pixels.length >= COLS * ROWS);

  const decoded = useMemo(() => {
    if (!base64Frame) return null;
    try {
      const bytes = decodeBase64(base64Frame);
      return bytes.length >= COLS * ROWS ? bytes : null;
    } catch (e) {
      console.error('Failed to decode base64 thermal feed', e);
      return null;
    }
  }, [base64Frame]);

  const pixels = decoded;

  const liveRgb = useMemo(() => {
    if (!live || !liveFrame) return null;
    const span = Math.max(0.25, liveFrame.max - liveFrame.min);
    const out = new Uint8Array(COLS * ROWS * 3);
    for (let i = 0; i < COLS * ROWS; i++) {
      const [r, g, b] = ironRgb((liveFrame.pixels[i] - liveFrame.min) / span);
      out[i * 3] = r;
      out[i * 3 + 1] = g;
      out[i * 3 + 2] = b;
    }
    return out;
  }, [live, liveFrame]);

  useEffect(() => {
    // Canvas rendering is web-only — guard ensures this block never executes on native
    if (Platform.OS !== 'web' || !canvasRef.current) return;
    const canvas = canvasRef.current;
    // Runtime type guard: verify the ref has canvas-like web APIs before using it
    if (typeof (canvas as any).getContext !== 'function') return;
    const ctx = (canvas as any).getContext('2d');
    if (!ctx) return;

    const tempCanvas = document.createElement('canvas');
    tempCanvas.width = COLS;
    tempCanvas.height = ROWS;
    const tempCtx = tempCanvas.getContext('2d');
    if (!tempCtx) return;

    const imgData = tempCtx.createImageData(COLS, ROWS);
    if (liveRgb) {
      for (let i = 0; i < COLS * ROWS; i++) {
        imgData.data[i * 4] = liveRgb[i * 3];
        imgData.data[i * 4 + 1] = liveRgb[i * 3 + 1];
        imgData.data[i * 4 + 2] = liveRgb[i * 3 + 2];
        imgData.data[i * 4 + 3] = 255;
      }
    } else if (pixels) {
      for (let i = 0; i < COLS * ROWS; i++) {
        const val = pixels[i];
        const colorStr = getHeatmapColor(val);
        const rgb = colorStr.match(/\d+/g);
        if (rgb) {
          imgData.data[i * 4] = parseInt(rgb[0]);
          imgData.data[i * 4 + 1] = parseInt(rgb[1]);
          imgData.data[i * 4 + 2] = parseInt(rgb[2]);
          imgData.data[i * 4 + 3] = 255;
        }
      }
    } else {
      ctx.clearRect(0, 0, width, height);
      return;
    }
    tempCtx.putImageData(imgData, 0, 0);
    // Live console frames render smoothed (matches the Pi console's default);
    // stored evidence frames keep the chunky pixel look so the two never read alike.
    ctx.imageSmoothingEnabled = !!liveRgb;
    ctx.clearRect(0, 0, width, height);
    ctx.drawImage(tempCanvas, 0, 0, width, height);
  }, [pixels, liveRgb, width, height]);

  const hasFrame = live || pixels !== null;

  return (
    <View style={[styles.container, { width, height, backgroundColor: colors.bg, borderRadius: 8 }, isFullscreen && styles.fullscreenContainer]}>
      {hasFrame ? (
        Platform.OS === 'web' ? (
          <canvas
            ref={canvasRef}
            width={width}
            height={height}
            style={{ display: 'block', borderRadius: 8 }}
          />
        ) : (
          <View style={styles.mobileGrid} accessibilityLabel="Thermal frame">
            <Svg width={width} height={height} viewBox="0 0 32 24">
              {Array.from({ length: ROWS }).map((_, y) =>
                Array.from({ length: COLS }).map((_, x) => {
                  const idx = y * COLS + x;
                  const fill = liveRgb
                    ? `rgb(${liveRgb[idx * 3]},${liveRgb[idx * 3 + 1]},${liveRgb[idx * 3 + 2]})`
                    : getHeatmapColor(pixels?.[idx] ?? 0);
                  return <Rect key={`${x}-${y}`} x={x} y={y} width={1} height={1} fill={fill} />;
                }),
              )}
            </Svg>
          </View>
        )
      ) : (
        <View style={styles.emptyState}>
          <Text style={[styles.emptyText, { color: colors.textSecondary }]}>
            No thermal frame available
          </Text>
        </View>
      )}

      {live && liveFrame ? (
        <>
          <ThermalMarker
            width={width}
            height={height}
            x={liveFrame.maxX}
            y={liveFrame.maxY}
            label={`HOT ${liveFrame.max.toFixed(1)}°C`}
            color="#FFFFFF"
          />
          <ThermalMarker
            width={width}
            height={height}
            x={liveFrame.minX}
            y={liveFrame.minY}
            label={`COLD ${liveFrame.min.toFixed(1)}°C`}
            color="#62D9FF"
          />
        </>
      ) : null}

      {hasFrame && (
        <View style={[styles.hudOverlay, { backgroundColor: colors.overlay }]}>
          {live && liveFrame ? (
            <>
              <Text style={[styles.hudText, { color: colors.accent }]}>
                LIVE · MLX90640 32×24 · {(liveFrame.fps ?? 0).toFixed(1)} FPS
              </Text>
              <Text style={[styles.hudText, { color: colors.accent }]}>
                IRON PALETTE · RANGE {liveFrame.min.toFixed(1)}–{liveFrame.max.toFixed(1)}°C
              </Text>
            </>
          ) : (
            <>
              <Text style={[styles.hudText, { color: colors.accent }]}>CAPTURED FRAME | RES: 32x24</Text>
              <Text style={[styles.hudText, { color: colors.accent }]}>MLX90640 STORED EVIDENCE</Text>
            </>
          )}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    position: 'relative',
    overflow: 'hidden',
  },
  fullscreenContainer: {
    borderRadius: 0,
    borderWidth: 0,
  },
  mobileGrid: {
    flex: 1,
  },
  emptyState: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  emptyText: {
    fontSize: 13,
    fontWeight: '600',
  },
  hudOverlay: {
    position: 'absolute',
    bottom: 8,
    left: 8,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 4,
  },
  hudText: {
    fontSize: 9,
    fontFamily: 'monospace',
    letterSpacing: 1,
  },
});
