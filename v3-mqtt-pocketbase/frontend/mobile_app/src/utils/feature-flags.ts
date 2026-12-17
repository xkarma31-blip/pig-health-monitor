/**
 * Build-time feature flags.
 *
 * Expo inlines `EXPO_PUBLIC_*` variables when it builds a bundle, so one
 * codebase ships two editions of the app:
 *
 *   EXPO_PUBLIC_ENABLE_CCTV unset / anything else → full app: CCTV panel,
 *       camera audio toggle, alert capture frames, /cctv proxy endpoint.
 *   EXPO_PUBLIC_ENABLE_CCTV=0 → defense edition: no CCTV UI, no camera
 *       polling, no alert capture frames, and /api/pi refuses the
 *       `cctv` and `camera-audio` endpoints.
 *
 * The alert `frame` field is a Tapo CCTV snapshot (`thermal_publish.py`
 * `_capture_frame`, `cough_classifier.capture_frame`), so the defense edition
 * hides it too — otherwise "no CCTV" would still show camera photos on every
 * alert that had one.
 */
export function cctvEnabled(raw: string | undefined): boolean {
  return raw !== '0';
}

export const CCTV_ENABLED = cctvEnabled(process.env.EXPO_PUBLIC_ENABLE_CCTV);
