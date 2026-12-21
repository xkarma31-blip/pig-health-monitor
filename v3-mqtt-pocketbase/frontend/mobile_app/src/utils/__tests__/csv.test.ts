/**
 * CSV export honesty/security: spreadsheet formula injection must not survive
 * into a downloaded file, while ordinary numbers stay numbers.
 */
import { csvCell } from '../csv';

let failures = 0;
// eslint-disable-next-line no-console
const report = (...args: unknown[]) => console.error(...args);

function expectEq(actual: unknown, expected: unknown, label: string) {
  if (!Object.is(actual, expected)) {
    failures += 1;
    report(`FAIL ${label}: expected ${String(expected)}, got ${String(actual)}`);
  }
}

expectEq(csvCell('=1+1'), "'=1+1", 'equals formula neutralised');
expectEq(csvCell('+SUM(A1)'), "'+SUM(A1)", 'plus formula neutralised');
expectEq(csvCell('-cmd|calc'), "'-cmd|calc", 'minus formula neutralised');
expectEq(csvCell('@import'), "'@import", 'at formula neutralised');
expectEq(csvCell('\t=1'), "'\t=1", 'tab formula neutralised');
expectEq(csvCell('-12.5'), '-12.5', 'negative number untouched');
expectEq(csvCell('39.2'), '39.2', 'plain number untouched');
expectEq(csvCell('a,b'), '"a,b"', 'comma quoted');
expectEq(csvCell('say "hi"'), '"say ""hi"""', 'quotes doubled');
expectEq(csvCell(null), '', 'null is empty');

if (failures === 0) {
  // eslint-disable-next-line no-console
  console.log('csv-export: 10 assertions passed');
} else {
  process.exitCode = 1;
}
