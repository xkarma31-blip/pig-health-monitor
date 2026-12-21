/**
 * Behavioral harness for the Expo Router telemetry bridge
 * (src/app/api/telemetry+api.ts) — the EAS Hosting counterpart of
 * api/telemetry.js. Same security contract: allowlisted collections, rebuilt
 * query, no blind passthrough, key stays upstream, honest upstream status.
 *
 * `fetch` is stubbed in-process: no network required.
 */
import { GET } from '../../app/api/telemetry+api';

let failures = 0;
// eslint-disable-next-line no-console
const report = (...args: unknown[]) => console.error(...args);

function expectEq(actual: unknown, expected: unknown, label: string) {
  if (!Object.is(actual, expected)) {
    failures += 1;
    report(`FAIL ${label}: expected ${String(expected)}, got ${String(actual)}`);
  }
}

type FetchCall = { url: string; init: RequestInit | undefined };
const calls: FetchCall[] = [];
const realFetch = globalThis.fetch;

function stubFetch(make: () => Response) {
  globalThis.fetch = (async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return make();
  }) as typeof fetch;
}

async function main() {
  process.env.PB_PROXY_URL = 'https://proxy.example';
  process.env.PB_PROXY_KEY = 'proxy-secret';

  // ── Collection allowlist: admins are never proxied ──
  calls.length = 0;
  let res = await GET(new Request('https://app.example/api/telemetry?collection=admins'));
  expectEq(res.status, 400, 'admins collection refused');
  expectEq(calls.length, 0, 'no upstream fetch for a refused collection');

  // ── Valid read: filter forwarded, perPage clamped, key stays upstream ──
  calls.length = 0;
  stubFetch(() =>
    new Response(JSON.stringify({ items: [], totalItems: 0 }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    }),
  );
  res = await GET(
    new Request(
      "https://app.example/api/telemetry?collection=alerts&filter=severity~'warning'&perPage=1000&evil=1",
    ),
  );
  expectEq(res.status, 200, 'valid read status');
  const url = new URL(calls[0]?.url ?? '');
  expectEq(url.pathname, '/api/collections/alerts/records', 'collection path');
  expectEq(url.searchParams.get('filter'), "severity~'warning'", 'filter forwarded');
  expectEq(url.searchParams.get('perPage'), '100', 'perPage clamped to the proxy cap');
  expectEq(url.searchParams.get('evil'), null, 'unknown query param dropped');
  expectEq(
    (calls[0]?.init?.headers as Record<string, string>)['X-PigPulse-Key'],
    'proxy-secret',
    'proxy key sent upstream',
  );
  expectEq(res.headers.get('x-pigpulse-key'), null, 'proxy key never returned');

  // ── Unsafe filter is refused before fetch ──
  calls.length = 0;
  res = await GET(
    new Request("https://app.example/api/telemetry?collection=alerts&filter=id='1';rm -rf /"),
  );
  expectEq(res.status, 400, 'unsafe filter refused');
  expectEq(calls.length, 0, 'no upstream fetch for an unsafe filter');

  // ── Upstream 429 is forwarded, not hidden as 502 ──
  stubFetch(() => new Response('slow down', { status: 429, headers: { 'retry-after': '30' } }));
  res = await GET(new Request('https://app.example/api/telemetry?collection=alerts'));
  expectEq(res.status, 429, 'upstream 429 forwarded');
  expectEq(res.headers.get('retry-after'), '30', 'Retry-After forwarded');

  // ── Missing configuration is a labelled 503 ──
  delete process.env.PB_PROXY_URL;
  res = await GET(new Request('https://app.example/api/telemetry?collection=alerts'));
  expectEq(res.status, 503, 'unconfigured bridge is 503');
  process.env.PB_PROXY_URL = 'https://proxy.example';

  globalThis.fetch = realFetch;
  if (failures === 0) {
    // eslint-disable-next-line no-console
    console.log('telemetry-expo-route: all assertions passed');
  } else {
    process.exitCode = 1;
  }
}

void main();
