import { formatBadgeCount } from '../badge-count';

let failures = 0;
const expectEq = (actual: unknown, expected: unknown, label: string) => {
  if (!Object.is(actual, expected)) {
    failures += 1;
    // eslint-disable-next-line no-console
    console.error(`FAIL ${label}: expected ${String(expected)}, got ${String(actual)}`);
  }
};

expectEq(formatBadgeCount(0), '', 'zero hides');
expectEq(formatBadgeCount(undefined), '', 'undefined hides');
expectEq(formatBadgeCount(NaN), '', 'NaN hides');
expectEq(formatBadgeCount(7), '7', 'small count exact');
expectEq(formatBadgeCount(99), '99', '99 exact');
expectEq(formatBadgeCount(100), '99+', '100 caps');
expectEq(formatBadgeCount(37220), '99+', 'real backlog caps');

if (failures === 0) {
  // eslint-disable-next-line no-console
  console.log('badge-count: 7 assertions passed');
} else {
  process.exitCode = 1;
}
