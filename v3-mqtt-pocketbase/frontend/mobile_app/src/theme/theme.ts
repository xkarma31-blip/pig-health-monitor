/**
 * PigPulse theme tokens — Pigpulse design system.
 *
 * Neutral canvas (near-white light / true near-black dark) with one
 * consistent brand green carried through the logo, icon chips, buttons,
 * and active states — same hue in both modes, just brighter in dark mode
 * so it stays legible.
 *
 * This module is PURE DATA (no JSX, no React). The React provider lives
 * in ThemeContext.tsx.
 */

// ── Core types ─────────────────────────────────────────────────────
export type ColorScheme = 'light' | 'dark';
export type ThemeMode = 'light' | 'dark' | 'auto';
export type SchemeOverride = ColorScheme | 'system';
export type Status = 'healthy' | 'watch' | 'alert' | 'info' | 'neutral' | 'normal' | 'elevated' | 'high' | 'critical';
export type ContrastLevel = 'normal' | 'high';

// ── Design tokens ──────────────────────────────────────────────────
export const spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
};

export const radius = {
  sm: 12,
  md: 16,
  lg: 22,
  xl: 28,
  pill: 999,
};

export const typography = {
  // Large title — screen headers (iOS "Large Title").
  h1: { fontSize: 34, fontWeight: '700' as const, letterSpacing: -0.7, lineHeight: 40 },
  // Headline — row titles and card titles.
  h2: { fontSize: 17, fontWeight: '600' as const, letterSpacing: -0.2 },
  label: { fontSize: 12, fontWeight: '600' as const, letterSpacing: 0.1 },
  // Section label: sentence case, quiet — no shouting capitals.
  caption: { fontSize: 13, fontWeight: '600' as const, letterSpacing: 0 },
  body: { fontSize: 15, fontWeight: '400' as const, lineHeight: 21 },
  bodySmall: { fontSize: 14, fontWeight: '400' as const, lineHeight: 20 },
  stat: { fontSize: 30, fontWeight: '700' as const, letterSpacing: -0.8 },
  title: { fontSize: 22, fontWeight: '700' as const, letterSpacing: -0.4 },
  // Extra iOS-style steps used by the redesigned screens.
  largeTitle: { fontSize: 34, fontWeight: '700' as const, letterSpacing: -0.7, lineHeight: 40 },
  sectionTitle: { fontSize: 22, fontWeight: '700' as const, letterSpacing: -0.4 },
  headline: { fontSize: 17, fontWeight: '600' as const, letterSpacing: -0.2 },
  callout: { fontSize: 16, fontWeight: '400' as const, lineHeight: 22 },
  footnote: { fontSize: 13, fontWeight: '400' as const, lineHeight: 18 },
  display: { fontSize: 56, fontWeight: '700' as const, letterSpacing: -1.6, lineHeight: 60 },
  // Hero scale — the opening headline and the one big thermal number.
  heroTitle: { fontSize: 42, fontWeight: '700' as const, letterSpacing: -1.4, lineHeight: 46 },
  heroValue: { fontSize: 52, fontWeight: '700' as const, letterSpacing: -1.4, lineHeight: 56 },
  heroUnit: { fontSize: 24, fontWeight: '600' as const, letterSpacing: -0.2, lineHeight: 30 },
  // Primary button label.
  buttonLabel: { fontSize: 18, fontWeight: '600' as const, letterSpacing: -0.1 },
  fontSize: {
    caption: 12,
    bodySmall: 14,
    body: 15,
    subhead: 15,
    headline: 17,
    title: 22,
    hero: 34,
  },
};

export const fontFamilies = {
  // SF Pro on Apple devices (the system font), Inter as the closest match elsewhere.
  body: "-apple-system, BlinkMacSystemFont, 'SF Pro Text', system-ui, Inter, sans-serif",
  heading: "-apple-system, BlinkMacSystemFont, 'SF Pro Display', system-ui, Inter, sans-serif",
  mono: 'JetBrainsMono, monospace',
};

// ── Color palettes ─────────────────────────────────────────────────
// Design tokens plus legacy alias keys so the pre-existing app surface
// (web screens, login, ThemeSwitcher, etc.) keeps resolving.

export interface ThemeColors {
  // Design tokens
  bg: string;
  surface: string;
  divider: string;
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  accent: string;
  accentSoft: string;
  onAccent: string;
  healthy: string;
  healthySoft: string;
  watch: string;
  watchSoft: string;
  alert: string;
  alertSoft: string;
  /** Really dangerous — the strongest severity (deep red). */
  critical: string;
  criticalSoft: string;
  info: string;
  infoSoft: string;
  // Legacy aliases (mapped to design tokens)
  background: string;
  surfaceVariant: string;
  surfaceAlt: string;
  backgroundVariant: string;
  primary: string;
  secondary: string;
  tertiary: string;
  error: string;
  errorContainer: string;
  success: string;
  successContainer: string;
  warning: string;
  warningContainer: string;
  infoContainer: string;
  textDisabled: string;
  text: string;
  white: string;
  border: string;
  borderVariant: string;
  shadow: string;
  overlay: string;
  facebook: string;
  badgeBg: string;
  badgeText: string;
  buttonPrimaryText: string;
  thermal: string;
}

const lightColors: ThemeColors = {
  // Design tokens
  bg: '#F2F6F1',
  surface: '#FFFFFF',
  divider: '#E3EAE1',
  textPrimary: '#1E2A20',
  textSecondary: '#6B7C6D',
  textMuted: '#5A6B5C',
  accent: '#1E8449',
  accentSoft: '#DFF3E4',
  onAccent: '#FFFFFF',
  healthy: '#2E7D4F',
  healthySoft: '#DFF3E4',
  watch: '#B26B00',
  watchSoft: '#FCE7C1',
  alert: '#D1362B',
  alertSoft: '#FBE3E0',
  critical: '#B3261E',
  criticalSoft: '#F9D2CE',
  info: '#2B6CB0',
  infoSoft: '#DCEBFA',
  // Legacy aliases
  background: '#F2F6F1',
  surfaceVariant: '#FFFFFF',
  surfaceAlt: '#F5F8F4',
  backgroundVariant: '#ECF0EB',
  primary: '#1E8449',
  secondary: '#156C3A',
  tertiary: '#2E7D4F',
  error: '#A14A3C',
  errorContainer: '#FBE3E0',
  success: '#2E7D4F',
  successContainer: '#DFF3E4',
  warning: '#A9762E',
  warningContainer: '#F1DFC0',
  infoContainer: '#DCEBFA',
  textDisabled: '#8B908C',
  text: '#1E2A20',
  white: '#FFFFFF',
  border: '#E3EAE1',
  borderVariant: '#E3EAE1',
  shadow: '#000000',
  overlay: '#000000',
  facebook: '#1877F2',
  badgeBg: '#ECF0EB',
  badgeText: '#3E5743',
  buttonPrimaryText: '#FFFFFF',
  thermal: '#FB9A2D',
};

const darkColors: ThemeColors = {
  // Design tokens
  bg: '#121314',
  surface: '#1D1F21',
  divider: '#2B2D2F',
  textPrimary: '#F2F3F1',
  textSecondary: '#A6A9A6',
  textMuted: '#A3A8A4',
  accent: '#3DDC84',
  accentSoft: '#16321F',
  onAccent: '#0A140E',
  healthy: '#3DDC84',
  healthySoft: '#16321F',
  watch: '#F5B042',
  watchSoft: '#3F3016',
  alert: '#FF6B5F',
  alertSoft: '#43211D',
  critical: '#FF5A4F',
  criticalSoft: '#4A1512',
  info: '#6DB3F2',
  infoSoft: '#1D3248',
  // Legacy aliases
  background: '#121314',
  surfaceVariant: '#1D1F21',
  surfaceAlt: '#282A2C',
  backgroundVariant: '#17191B',
  primary: '#3DDC84',
  secondary: '#34C875',
  tertiary: '#3DDC84',
  error: '#D06B5A',
  errorContainer: '#43211D',
  success: '#3DDC84',
  successContainer: '#16321F',
  warning: '#D9A05B',
  warningContainer: '#3D3121',
  infoContainer: '#1D3248',
  textDisabled: '#8B908C',
  text: '#F2F3F1',
  white: '#FFFFFF',
  border: '#2B2D2F',
  borderVariant: '#2B2D2F',
  shadow: '#000000',
  overlay: '#000000',
  facebook: '#1877F2',
  badgeBg: '#282A2C',
  badgeText: '#A6A9A6',
  buttonPrimaryText: '#0A140E',
  thermal: '#FB9A2D',
};

// ── Status colors ──────────────────────────────────────────────────
export const statusColor = (colors: ThemeColors, status: Status) => {
  switch (status) {
    case 'healthy':
      return { fg: colors.healthy, bg: colors.healthySoft };
    case 'watch':
    case 'elevated':
      return { fg: colors.watch, bg: colors.watchSoft };
    case 'alert':
    case 'high':
      return { fg: colors.alert, bg: colors.alertSoft };
    case 'critical':
      return { fg: colors.critical, bg: colors.criticalSoft };
    case 'info':
      return { fg: colors.info, bg: colors.infoSoft };
    default:
      return { fg: colors.textMuted, bg: colors.divider };
  }
};

// ── Depth & material helpers ───────────────────────────────────────
// Light mode lifts cards with a soft, layered shadow; dark mode has no
// visible shadow, so surfaces separate with a lighter fill + a hairline.

/** `#RRGGBB` → `rgba(r,g,b,a)`. Falls back to the input for non-hex values. */
export function withAlpha(hex: string, alpha: number): string {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return hex;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/** Blend two `#RRGGBB` colours (t = share of `b`). Used to derive AA-safe text shades from the palette. */
export function mixHex(a: string, b: string, t: number): string {
  const pa = /^#([0-9a-f]{6})$/i.exec(a.trim());
  const pb = /^#([0-9a-f]{6})$/i.exec(b.trim());
  if (!pa || !pb) return a;
  const x = parseInt(pa[1], 16);
  const y = parseInt(pb[1], 16);
  const ch = (shift: number) =>
    Math.round(((x >> shift) & 255) * (1 - t) + ((y >> shift) & 255) * t);
  return `#${[16, 8, 0].map((sh) => ch(sh).toString(16).padStart(2, '0')).join('')}`;
}

/**
 * Secondary text that clears WCAG AA on every surface. The palette's
 * `textSecondary` is ~4.4:1 on white and ~4.1:1 on the page canvas in light
 * mode; deepening it a touch toward `textPrimary` keeps the same hue.
 */
export function readableSecondary(theme: { colors: ThemeColors; isDark: boolean }): string {
  const { colors, isDark } = theme;
  return isDark ? colors.textSecondary : mixHex(colors.textSecondary, colors.textPrimary, 0.24);
}

/** Status foreground tuned for small text on its soft background. */
export function readableStatus(theme: { colors: ThemeColors; isDark: boolean }, fg: string): string {
  return theme.isDark ? fg : mixHex(fg, theme.colors.textPrimary, 0.3);
}

export type ElevationLevel = 0 | 1 | 2 | 3;

export interface ElevationStyle {
  shadowColor: string;
  shadowOffset: { width: number; height: number };
  shadowOpacity: number;
  shadowRadius: number;
  elevation: number;
  borderWidth: number;
  borderColor: string;
}

export function elevation(
  theme: { colors: ThemeColors; isDark: boolean },
  level: ElevationLevel = 1,
): ElevationStyle {
  const { colors, isDark } = theme;
  const steps = [
    { y: 0, r: 0, o: 0, e: 0 },
    { y: 2, r: 10, o: 0.06, e: 1 },
    { y: 6, r: 20, o: 0.09, e: 3 },
    { y: 14, r: 32, o: 0.14, e: 8 },
  ][level];
  return {
    shadowColor: colors.shadow,
    shadowOffset: { width: 0, height: steps.y },
    shadowOpacity: isDark ? 0 : steps.o,
    shadowRadius: steps.r,
    elevation: isDark ? 0 : steps.e,
    borderWidth: isDark && level > 0 ? 1 : 0,
    borderColor: colors.divider,
  };
}

/** Translucent "glass" fill for floating bars and chips. */
export function glassFill(theme: { colors: ThemeColors; isDark: boolean }, strength = 0.82): string {
  return withAlpha(theme.colors.surface, theme.isDark ? Math.min(strength, 0.86) : strength);
}

// ── Theme shape ────────────────────────────────────────────────────
export type ThemeTypography = typeof typography;
export type ThemeSpacing = typeof spacing;

export interface ThemeMetrics {
  breakpoints: { xs: number; sm: number; md: number; lg: number; xl: number };
  mediaQuery: string;
}

export interface Theme {
  colors: ThemeColors;
  spacing: typeof spacing;
  borderRadius: typeof radius;
  typography: ThemeTypography;
  mode: ColorScheme;
  isDark: boolean;
  contrast: ContrastLevel;
  fontFamilies: typeof fontFamilies;
  metrics: ThemeMetrics;
}

const baseMetrics: ThemeMetrics = {
  breakpoints: { xs: 0, sm: 600, md: 960, lg: 1280, xl: 1920 },
  mediaQuery: '(min-width: 600px)',
};

// ── Full themes ────────────────────────────────────────────────────
export const brand = { green: '#109648' } as const;

export const lightTheme: Theme = {
  colors: lightColors,
  spacing,
  borderRadius: radius,
  typography,
  mode: 'light',
  isDark: false,
  contrast: 'normal',
  fontFamilies,
  metrics: baseMetrics,
};

export const darkTheme: Theme = {
  colors: darkColors,
  spacing,
  borderRadius: radius,
  typography,
  mode: 'dark',
  isDark: true,
  contrast: 'normal',
  fontFamilies,
  metrics: baseMetrics,
};

export const highContrastTheme: Theme = {
  colors: {
    ...darkColors,
    bg: '#0B0C0B',
    surface: '#17181A',
    divider: '#3A3D3F',
    textPrimary: '#FFFFFF',
    textSecondary: '#D0D3D0',
    textMuted: '#B0B4B1',
    accent: '#4DE59A',
    healthy: '#4DE59A',
    watch: '#FFC46B',
    alert: '#FF8A77',
    info: '#9FC7E8',
    background: '#0B0C0B',
    border: '#3A3D3F',
  },
  spacing,
  borderRadius: radius,
  typography,
  mode: 'dark',
  isDark: true,
  contrast: 'high',
  fontFamilies,
  metrics: baseMetrics,
};

const resolveSystemScheme = (): ColorScheme => {
  if (typeof window !== 'undefined' && window.matchMedia) {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  return 'light';
};

export function getTheme(mode: ThemeMode, contrast: ContrastLevel = 'normal'): Theme {
  const resolved: ColorScheme = mode === 'auto' ? resolveSystemScheme() : mode;
  const base = resolved === 'dark' ? darkTheme : lightTheme;
  return contrast === 'high' ? highContrastTheme : base;
}

/**
 * Paint the document canvas from the resolved theme and declare the colour
 * scheme we support.
 *
 * Why this exists: the app decides its own palette, so the browser must not
 * also "help". Chromium's Auto Dark Mode (shipped on Brave for Android as
 * Settings → Appearance → Night mode) re-darkens pages that look light. When
 * it guesses on a page that already handles dark mode itself, the result is a
 * half-inverted document — white canvas, dark translucent panels, and a theme
 * toggle that appears to change only the background.
 *
 * `color-scheme: only light|dark` is the CSS-level opt-out from that behaviour
 * (the `only` keyword forbids UA overrides). Painting html/body is the second
 * half: without an explicit canvas colour, anything React does not paint falls
 * through to the browser default, which is white.
 */
export function applyDocumentCanvas(theme: Theme): void {
  if (typeof document === 'undefined') return;
  const canvas = theme.colors.bg || (theme.isDark ? '#121314' : '#F2F6F1');
  const root = document.documentElement;
  root.style.backgroundColor = canvas;
  root.style.colorScheme = theme.isDark ? 'only dark' : 'only light';
  if (document.body) document.body.style.backgroundColor = canvas;
  root.setAttribute('data-pigpulse-scheme', theme.isDark ? 'dark' : 'light');
}

// ── Semantic helpers ───────────────────────────────────────────────
export function presetOnSolidBg(theme: Theme, preset: 'primary' | 'onPrimary' | 'accent' | 'onAccent' | 'destructive' | 'onDestructive' | 'surface' | 'onSurface' | 'muted' | 'onMuted') {
  switch (preset) {
    case 'onPrimary':
      return theme.colors.buttonPrimaryText;
    case 'onAccent':
      return theme.colors.onAccent;
    case 'destructive':
      return theme.colors.alert;
    case 'onDestructive':
      return '#FFFFFF';
    case 'onSurface':
      return theme.colors.textPrimary;
    case 'muted':
      return theme.colors.textMuted;
    case 'onMuted':
      return '#FFFFFF';
    case 'primary':
      return theme.colors.accent;
    case 'accent':
      return theme.colors.accent;
    case 'surface':
      return theme.colors.surface;
    default:
      return theme.colors.textPrimary;
  }
}

export function semanticSurface(theme: Theme, semantic: 'primary' | 'accent' | 'destructive' | 'surface' | 'muted' | 'warning') {
  switch (semantic) {
    case 'primary':
      return theme.colors.accentSoft;
    case 'accent':
      return theme.colors.accentSoft;
    case 'destructive':
      return theme.colors.alertSoft;
    case 'warning':
      return theme.colors.watchSoft;
    case 'muted':
      return theme.colors.badgeBg;
    case 'surface':
    default:
      return theme.colors.surface;
  }
}

export function screenContainerStyle(theme: Theme, { padded = true, translucent = false }: { padded?: boolean; translucent?: boolean } = {}) {
  return {
    flex: 1 as const,
    backgroundColor: translucent ? 'transparent' : theme.colors.bg,
    paddingHorizontal: padded ? theme.spacing.lg : 0,
  };
}

export function headingFontFamily(theme: Theme) {
  return theme.fontFamilies.heading;
}

export function bodyFontFamily(theme: Theme) {
  return theme.fontFamilies.body;
}

export function monoFontFamily(theme: Theme) {
  return theme.fontFamilies.mono;
}