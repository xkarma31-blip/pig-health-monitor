/**
 * Behavioral tests for the build-time feature flags. Plain import-time
 * assertions, same convention as the other utils tests.
 */
import { cctvEnabled } from '../feature-flags';

let failures = 0;
// eslint-disable-next-line no-console
const report = (...args: unknown[]) => console.error(...args);

function expectEq(actual: unknown, expected: unknown, label: string) {
  if (!Object.is(actual, expected)) {
    failures += 1;
    report(`FAIL ${label}: expected ${String(expected)}, got ${String(actual)}`);
  }
}

// Default build keeps the full app (unset or any non-'0' value).
expectEq(cctvEnabled(undefined), true, 'unset → CCTV enabled');
expectEq(cctvEnabled(''), true, 'empty → CCTV enabled');
expectEq(cctvEnabled('1'), true, 'explicit 1 → CCTV enabled');
expectEq(cctvEnabled('true'), true, 'true → CCTV enabled');

// The defense edition is turned off by the exact flag value.
expectEq(cctvEnabled('0'), false, 'explicit 0 → CCTV disabled');

if (failures === 0) {
  // eslint-disable-next-line no-console
  console.log('feature-flags: 5 assertions passed');
} else {
  process.exitCode = 1;
}
