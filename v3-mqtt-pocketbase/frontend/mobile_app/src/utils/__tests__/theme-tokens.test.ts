/**
 * Behavioral tests for the design-system tokens introduced by the UI merge:
 * the colour helpers (`withAlpha`, `mixHex`, `readableSecondary`,
 * `readableStatus`), the `critical` severity pair, the radius/typography
 * scale, and the hero-scale type used by the opening screen and the thermal
 * hero. Plain import-time assertions, same convention as the other utils
 * tests.
 */
import {
  darkTheme,
  lightTheme,
  mixHex,
  readableSecondary,
  readableStatus,
  statusColor,
  withAlpha,
} from '../../theme/theme';

let failures = 0;
// eslint-disable-next-line no-console
const report = (...args: unknown[]) => console.error(...args);

function expectEq(actual: unknown, expected: unknown, label: string) {
  if (!Object.is(actual, expected)) {
    failures += 1;
    report(`FAIL ${label}: expected ${String(expected)}, got ${String(actual)}`);
  }
}

function expectTrue(actual: boolean, label: string) {
  if (!actual) {
    failures += 1;
    report(`FAIL ${label}: expected true, got false`);
  }
}

const HEX6 = /^#[0-9a-f]{6}$/i;

// ── withAlpha ───────────────────────────────────────────────────────
expectEq(withAlpha('#FFFFFF', 0.5), 'rgba(255, 255, 255, 0.5)', 'withAlpha white');
expectEq(withAlpha('#1E8449', 0), 'rgba(30, 132, 73, 0)', 'withAlpha brand green');
expectEq(withAlpha('rgb(1,2,3)', 0.5), 'rgb(1,2,3)', 'withAlpha falls back on non-hex');

// ── mixHex ──────────────────────────────────────────────────────────
expectEq(mixHex('#000000', '#FFFFFF', 0.5), '#808080', 'mixHex half way');
expectEq(mixHex('#000000', '#FFFFFF', 0), '#000000', 'mixHex t=0 keeps a');
expectEq(mixHex('#000000', '#FFFFFF', 1), '#ffffff', 'mixHex t=1 takes b');
expectEq(mixHex('nope', '#FFFFFF', 0.5), 'nope', 'mixHex falls back on non-hex');

// ── readableSecondary / readableStatus ───────────────────────────────
// Light mode deepens the secondary text toward the primary so it clears AA;
// dark mode already has the contrast and must not be shifted.
expectTrue(readableSecondary(lightTheme) !== lightTheme.colors.textSecondary, 'light secondary is deepened');
expectTrue(HEX6.test(readableSecondary(lightTheme)), 'light secondary stays a hex colour');
expectEq(readableSecondary(darkTheme), darkTheme.colors.textSecondary, 'dark secondary unchanged');
expectTrue(readableStatus(lightTheme, lightTheme.colors.alert) !== lightTheme.colors.alert, 'light status is deepened');
expectEq(readableStatus(darkTheme, darkTheme.colors.alert), darkTheme.colors.alert, 'dark status unchanged');

// ── Severity + scale tokens ─────────────────────────────────────────
expectEq(statusColor(lightTheme.colors, 'critical').fg, lightTheme.colors.critical, 'critical status foreground');
expectEq(statusColor(lightTheme.colors, 'critical').bg, lightTheme.colors.criticalSoft, 'critical status background');
expectTrue(HEX6.test(lightTheme.colors.critical), 'light critical is a hex colour');
expectTrue(HEX6.test(darkTheme.colors.critical), 'dark critical is a hex colour');
expectTrue(HEX6.test(lightTheme.colors.criticalSoft), 'light criticalSoft is a hex colour');
expectTrue(HEX6.test(darkTheme.colors.criticalSoft), 'dark criticalSoft is a hex colour');

expectEq(lightTheme.borderRadius.sm, 12, 'radius.sm');
expectEq(lightTheme.borderRadius.md, 16, 'radius.md');
expectEq(lightTheme.borderRadius.lg, 22, 'radius.lg');
expectEq(lightTheme.borderRadius.xl, 28, 'radius.xl');

expectEq(lightTheme.typography.heroTitle.fontSize, 42, 'heroTitle size');
expectEq(lightTheme.typography.heroValue.fontSize, 52, 'heroValue size');
expectEq(lightTheme.typography.heroUnit.fontSize, 24, 'heroUnit size');
expectEq(lightTheme.typography.buttonLabel.fontSize, 18, 'buttonLabel size');
expectEq(darkTheme.typography.heroTitle.fontSize, 42, 'heroTitle size in dark');

// Nothing in the type scale may fall below the 11 px floor.
expectTrue(
  Object.values(lightTheme.typography.fontSize).every((size) => size >= 11),
  'font-size floor',
);

if (failures === 0) {
  // eslint-disable-next-line no-console
  console.log('theme-tokens: 26 assertions passed');
} else {
  process.exitCode = 1;
}
