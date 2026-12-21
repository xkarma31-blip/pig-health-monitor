/**
 * PigPulse / Pig Health Monitor — landing page config (single source of truth)
 * Update URLs here; index.html loads this before other scripts.
 */
window.PIGPULSE_CONFIG = {
  version: '2.1.0',
  productName: 'PigPulse',
  protocolName: 'Sovereign Aqua Protocol',
  researchTitle: 'Multimodal TinyML Acoustic Safeguard for Open-Air Swine Farming',

  /** Canonical production app (Expo web; redeployed 2026-12-21 from the polished build) */
  appUrl: 'https://pigpulse.expo.app',

  /** Local preview dashboard; selected only on localhost by bootstrap.js. */
  localAppUrl: 'http://localhost:8094/app',

  /**
   * Marketing / portfolio host (this HTML landing).
   * Set after `vercel --prod` from landing_page/ — e.g. pig-health-research-portfolio.vercel.app
   */
  landingUrl: 'https://pig-health-research-portfolio.vercel.app',

  /** Legacy alias — redirects mentally to appUrl; do not use for new links */
  legacyAppUrl: 'https://mobileapp-lyart.vercel.app',

  repoUrl: 'https://codeberg.org/Solrahk/pig-health-monitor',
  docsPath: '/docs/PLAN_INDEX.md',

  /** Deep link scheme for native Expo build — app.json scheme is `pighealth` */
  appDeepLink: 'pighealth://',

  /**
   * APK distributed via EAS builds (see mobile_app/eas.json).
   * Points to the defense edition (no CCTV) — EAS build 629374e7,
   * profile preview-nocctv, versionCode 2, commit addf88b. The archived full
   * edition (with camera) stays available via fullApkUrl / fullEditionUrl.
   */
  apkUrl: 'https://expo.dev/artifacts/eas/p3ft8fs_gyY1-TbaL7RtSrmiefyRz_SoLr4VUElYjho.apk',
  apkBuildCommand: 'cd mobile_app && npx eas build --platform android --profile preview-nocctv',

  /** Archived full edition (with CCTV) — immutable web deployment + APK artifact. */
  fullEditionUrl: 'https://pigpulse--6fs1ss97z2.expo.app',
  fullApkUrl: 'https://expo.dev/artifacts/eas/4GMkDkXljo_M9oA8tb-1SqEno7MwhqPyl0Umkaqz-OE.apk',

  /** Backend (Firebase retired 2026-09-07; PocketBase is the only DB). */
  backend: {
    name: 'PocketBase (self-hosted, Pi + laptop mirror)',
    pathPattern: '/api/collections/telemetry/records',
  },
};
