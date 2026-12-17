/**
 * Behavioral tests for the opening (welcome) screen's routing rule and the
 * brand mark's geometry. Plain import-time assertions, same convention as the
 * other utils tests.
 */
import { welcomeDestination } from '../welcomeFlow';
import { MARK_ANCHORS, MARK_BOUNDS, MARK_PATH, MARK_TAIL } from '../../components/brand/markPath';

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

const CANVAS = 1024;

// ── Routing ─────────────────────────────────────────────────────────
expectEq(welcomeDestination(true), '/tabs', 'setup done → dashboard');
expectEq(welcomeDestination(false), '/setup', 'setup not done → setup wizard');

// ── Brand mark geometry ─────────────────────────────────────────────
expectTrue(MARK_PATH.length > 0, 'mark path is not empty');
expectTrue(MARK_PATH.startsWith('M'), 'mark path starts with a move');
expectTrue(MARK_BOUNDS.width > 0 && MARK_BOUNDS.height > 0, 'mark bounds have a size');
expectTrue(MARK_BOUNDS.x >= 0 && MARK_BOUNDS.y >= 0, 'mark bounds start inside the canvas');
expectTrue(
  MARK_BOUNDS.x + MARK_BOUNDS.width <= CANVAS && MARK_BOUNDS.y + MARK_BOUNDS.height <= CANVAS,
  'mark bounds stay inside the canvas',
);
expectTrue(
  MARK_TAIL.x >= MARK_BOUNDS.x && MARK_TAIL.x <= MARK_BOUNDS.x + MARK_BOUNDS.width,
  'tail curl sits inside the mark bounds',
);
expectTrue(
  MARK_TAIL.y >= MARK_BOUNDS.y && MARK_TAIL.y <= MARK_BOUNDS.y + MARK_BOUNDS.height,
  'tail curl sits inside the mark bounds vertically',
);
for (const [name, point] of Object.entries(MARK_ANCHORS)) {
  expectTrue(point.x >= 0 && point.x <= CANVAS, `${name} x inside the canvas`);
  expectTrue(point.y >= 0 && point.y <= CANVAS, `${name} y inside the canvas`);
}

if (failures === 0) {
  // eslint-disable-next-line no-console
  console.log('welcome-flow: 12 assertions passed');
} else {
  process.exitCode = 1;
}
