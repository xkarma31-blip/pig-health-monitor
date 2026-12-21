/**
 * Behavioral tests for ambient freshness presentation.
 * Plain import-time assertions, same convention as thermal-diagnostics.test.ts.
 */
import {
  ambientFreshnessView,
  formatAmbientAge,
} from '../ambient-freshness';
import type { PiAmbientData } from '../pi-thermal';

let failures = 0;
// eslint-disable-next-line no-console
const report = (...args: unknown[]) => console.error(...args);

function expectEq(actual: unknown, expected: unknown, label: string) {
  if (!Object.is(actual, expected)) {
    failures += 1;
    report(`FAIL ${label}: expected ${String(expected)}, got ${String(actual)}`);
  }
}

function expectMatch(actual: string, pattern: RegExp, label: string) {
  if (!pattern.test(actual)) {
    failures += 1;
    report(`FAIL ${label}: ${JSON.stringify(actual)} did not match ${pattern}`);
  }
}

// 1. New live payload: labelled objects are the source of truth.
const live: PiAmbientData = {
  state: 'live',
  isLive: true,
  temperature: 24.4,
  humidity: 61.2,
  temperatureInfo: { value: 24.4, ageS: 5, state: 'live', source: 'mqtt', isLive: true },
  humidityInfo: { value: 61.2, ageS: 5, state: 'live', source: 'mqtt', isLive: true },
  freshness: {
    state: 'live', stateReason: 'reading within freshness window', ageS: 5,
    live: true, source: 'mqtt', updatedAtMs: 1_700_000_000_000,
  },
};
const liveView = ambientFreshnessView(live);
expectEq(liveView.live, true, 'live flag');
expectEq(liveView.badge, 'LIVE', 'live badge');
expectEq(liveView.tone, 'live', 'live tone');
expectEq(liveView.temperature, 24.4, 'live temp');
expectEq(liveView.humidity, 61.2, 'live humidity');
expectEq(liveView.ageLabel, '5s ago', 'live age');
expectEq(liveView.summary, 'LIVE · 5s ago · MQTT', 'live summary');

// 2. Stale payload: flat keys are null, labelled object holds the last-known
//    value — it must stay visible, clearly labelled STALE.
const stale: PiAmbientData = {
  state: 'stale',
  isLive: false,
  temperature: null,
  humidity: null,
  temperatureInfo: { value: 34.2, ageS: 420, state: 'stale', source: 'mqtt', isLive: false },
  humidityInfo: { value: 58.9, ageS: 420, state: 'stale', source: 'mqtt', isLive: false },
  freshness: {
    state: 'stale', stateReason: 'last ambient read 420 s ago', ageS: 420,
    live: false, source: 'mqtt', updatedAtMs: 1_699_999_580_000,
  },
};
const staleView = ambientFreshnessView(stale);
expectEq(staleView.live, false, 'stale not live');
expectEq(staleView.badge, 'STALE', 'stale badge');
expectEq(staleView.temperature, 34.2, 'stale last-known temp stays visible');
expectEq(staleView.humidity, 58.9, 'stale last-known humidity stays visible');
expectEq(staleView.ageLabel, '7m ago', 'stale age');
expectEq(staleView.stateReason, 'last ambient read 420 s ago', 'state reason');

// 3. Retained replay: never live, even if a mislabelled payload says live.
const retained: PiAmbientData = {
  state: 'live',
  isLive: true,
  temperature: null,
  humidity: null,
  temperatureInfo: { value: 22.0, ageS: 30, state: 'live', source: 'retained', isLive: true },
  humidityInfo: { value: 55.0, ageS: 30, state: 'live', source: 'retained', isLive: true },
  freshness: {
    state: 'live', stateReason: null, ageS: 30,
    live: true, source: 'retained', updatedAtMs: 1_699_999_970_000,
  },
};
const retainedView = ambientFreshnessView(retained);
expectEq(retainedView.live, false, 'retained never live');
expectEq(retainedView.tone, 'retained', 'retained tone');
expectEq(retainedView.badge, 'RETAINED — LAST KNOWN', 'retained badge');
expectEq(retainedView.temperature, 22.0, 'retained last-known temp');
expectEq(retainedView.sourceLabel, 'MQTT retained (last known)', 'retained source label');

// 4. Legacy console (no labelled objects / freshness): flat keys still work.
const legacyLive: PiAmbientData = {
  state: 'live', temperature: 24.5, humidity: 61, ambientAgeS: 12, mqttConnected: true,
};
const legacyLiveView = ambientFreshnessView(legacyLive);
expectEq(legacyLiveView.live, true, 'legacy live');
expectEq(legacyLiveView.badge, 'LIVE', 'legacy live badge');
expectEq(legacyLiveView.temperature, 24.5, 'legacy live temp');
expectEq(legacyLiveView.ageLabel, '12s ago', 'legacy live age');

const legacyStale: PiAmbientData = {
  state: 'stale', temperature: 24.5, humidity: 61, ambientAgeS: 400,
};
const legacyStaleView = ambientFreshnessView(legacyStale);
expectEq(legacyStaleView.live, false, 'legacy stale not live');
expectEq(legacyStaleView.badge, 'STALE', 'legacy stale badge');
expectEq(legacyStaleView.temperature, 24.5, 'legacy stale value stays visible');

// 5. Offline / missing states map to honest badges, never LIVE.
const offline = ambientFreshnessView({ state: 'esp-offline', temperature: null, humidity: null });
expectEq(offline.tone, 'offline', 'esp offline tone');
expectEq(offline.badge, 'ESP OFFLINE', 'esp offline badge');
expectEq(offline.temperature, null, 'esp offline temp');

const mqttOffline = ambientFreshnessView({ state: 'mqtt-offline' });
expectEq(mqttOffline.badge, 'MQTT OFFLINE', 'mqtt offline badge');

const shtMissing = ambientFreshnessView({ state: 'sht-missing' });
expectEq(shtMissing.badge, 'NO SENSOR DATA', 'sht-missing badge');
expectEq(shtMissing.tone, 'nodata', 'sht-missing tone');

// 6. Malformed / empty payload must not throw.
const empty = ambientFreshnessView({});
expectEq(empty.live, false, 'empty not live');
expectEq(empty.badge, 'NO DATA', 'empty badge');
expectEq(empty.temperature, null, 'empty temp');
expectEq(empty.ageLabel, 'age unknown', 'empty age');

// 7. Age formatting boundaries.
expectEq(formatAmbientAge(null), 'age unknown', 'age null');
expectEq(formatAmbientAge(undefined), 'age unknown', 'age undefined');
expectEq(formatAmbientAge(0), '0s ago', 'age 0');
expectEq(formatAmbientAge(125), '2m ago', 'age 2m');
expectEq(formatAmbientAge(7200), '2h ago', 'age 2h');
expectMatch(formatAmbientAge(172800), /^2\.0d ago$/, 'age days');

if (failures === 0) {
  // eslint-disable-next-line no-console
  console.log('ambient-freshness: all assertions passed');
} else {
  process.exitCode = 1;
}
