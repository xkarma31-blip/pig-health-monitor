/**
 * Behavioral harness for the Expo Router Pi bridge (src/app/api/pi+api.ts).
 *
 * The Vercel function is covered by api/__tests__/pi.bridge.test.mjs; this one
 * exercises the OTHER live surface with the same security contract:
 *   - defense edition (EXPO_PUBLIC_ENABLE_CCTV=0) refuses CCTV endpoints
 *     before any upstream fetch;
 *   - HEAD on a capture endpoint never starts a capture;
 *   - query params are forwarded, `ep` is stripped, the proxy key never leaks
 *     into the response;
 *   - binary captures are no-store + nosniff and keep the Pi clock header;
 *   - upstream failures are passed through honestly.
 *
 * `fetch` is stubbed in-process: no network, no Pi required.
 */
import { GET, HEAD } from '../../app/api/pi+api';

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

  // ── Defense edition: CCTV endpoints are refused before any fetch ──
  process.env.EXPO_PUBLIC_ENABLE_CCTV = '0';
  calls.length = 0;
  let res = await GET(new Request('https://app.example/api/pi?ep=cctv'));
  expectEq(res.status, 400, 'cctv refused when disabled');
  res = await GET(new Request('https://app.example/api/pi?ep=camera-audio'));
  expectEq(res.status, 400, 'camera-audio refused when disabled');
  expectEq(calls.length, 0, 'no upstream fetch for refused CCTV endpoints');

  // ── HEAD never starts a capture ──
  res = await HEAD(new Request('https://app.example/api/pi?ep=esp/record', { method: 'HEAD' }));
  expectEq(res.status, 405, 'HEAD esp/record refused');
  expectEq(res.headers.get('allow'), 'GET, OPTIONS', 'HEAD refusal advertises GET');
  res = await HEAD(new Request('https://app.example/api/pi?ep=esp/stream', { method: 'HEAD' }));
  expectEq(res.status, 405, 'HEAD esp/stream refused');
  expectEq(calls.length, 0, 'no upstream fetch for capture HEADs');

  // ── Unknown endpoint is refused ──
  res = await GET(new Request('https://app.example/api/pi?ep=admin'));
  expectEq(res.status, 400, 'unknown endpoint refused');

  // ── Binary capture: headers, query forwarding, key stays server-side ──
  process.env.EXPO_PUBLIC_ENABLE_CCTV = '1';
  calls.length = 0;
  stubFetch(() =>
    new Response(new Uint8Array([1, 2, 3]), {
      status: 200,
      headers: { 'content-type': 'image/jpeg', 'x-frame-ts': '1766000000123' },
    }),
  );
  res = await GET(new Request('https://app.example/api/pi?ep=cctv&snapshot=1'));
  expectEq(res.status, 200, 'cctv passthrough status');
  expectEq(res.headers.get('content-type'), 'image/jpeg', 'cctv content type');
  expectEq(res.headers.get('cache-control'), 'no-store', 'cctv is not cacheable');
  expectEq(res.headers.get('x-content-type-options'), 'nosniff', 'cctv nosniff');
  expectEq(res.headers.get('x-frame-ts'), '1766000000123', 'Pi clock header forwarded');
  expectEq(calls[0]?.url, 'https://proxy.example/pi/cctv?snapshot=1', 'ep stripped, query kept');
  expectEq(
    (calls[0]?.init?.headers as Record<string, string>)['X-PigPulse-Key'],
    'proxy-secret',
    'proxy key sent upstream',
  );
  expectEq(res.headers.get('x-pigpulse-key'), null, 'proxy key never returned to the client');

  // ── JSON read passthrough ──
  calls.length = 0;
  stubFetch(() =>
    new Response('{"ok":true}', { status: 200, headers: { 'content-type': 'application/json' } }),
  );
  res = await GET(new Request('https://app.example/api/pi?ep=data&ts=42'));
  expectEq(res.status, 200, 'data passthrough status');
  expectEq(await res.text(), '{"ok":true}', 'data body forwarded');
  expectEq(calls[0]?.url, 'https://proxy.example/pi/data?ts=42', 'data query forwarded');

  // ── Upstream failure is forwarded honestly (not turned into 200) ──
  stubFetch(() => new Response('sensor read failed', { status: 503 }));
  res = await GET(new Request('https://app.example/api/pi?ep=health'));
  expectEq(res.status, 503, 'upstream status preserved');
  expectEq(await res.text(), 'sensor read failed', 'upstream reason preserved');

  // ── Unreachable upstream is a labelled 502, never a fake success ──
  globalThis.fetch = (async () => {
    throw new Error('boom');
  }) as typeof fetch;
  res = await GET(new Request('https://app.example/api/pi?ep=data'));
  expectEq(res.status, 502, 'unreachable upstream is 502');
  expectEq((await res.json()).error, 'pi unreachable', 'unreachable reason is explicit');

  // ── Missing configuration is a labelled 503 ──
  delete process.env.PB_PROXY_URL;
  res = await GET(new Request('https://app.example/api/pi?ep=data'));
  expectEq(res.status, 503, 'unconfigured bridge is 503');
  process.env.PB_PROXY_URL = 'https://proxy.example';

  globalThis.fetch = realFetch;
  if (failures === 0) {
    // eslint-disable-next-line no-console
    console.log('pi-expo-route: all assertions passed');
  } else {
    process.exitCode = 1;
  }
}

void main();
