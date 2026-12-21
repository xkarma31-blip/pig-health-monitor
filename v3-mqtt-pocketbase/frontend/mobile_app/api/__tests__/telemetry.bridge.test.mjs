/**
 * Behavioural tests for the public telemetry bridge (`api/telemetry.js`).
 *
 * Invariants: read-only, allowlisted collections only, the query is rebuilt
 * from an allowlist (no blind passthrough), the proxy key stays server-side,
 * and upstream status is never silently turned into a fake success.
 *
 * Run:  node --test api/__tests__/telemetry.bridge.test.mjs
 */

/* global Response */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BRIDGE = path.join(HERE, '..', 'telemetry.js');

const src = fs.readFileSync(BRIDGE, 'utf8');
const { default: handler } = await import(
  'data:text/javascript;base64,' + Buffer.from(src, 'utf8').toString('base64')
);

function makeReq(method, query = {}) {
  return { method, url: '/api/telemetry', headers: {}, query };
}

function makeRes() {
  return {
    statusCode: null,
    body: null,
    headers: {},
    ended: false,
    setHeader(key, value) {
      this.headers[String(key).toLowerCase()] = value;
      return this;
    },
    status(code) {
      this.statusCode = code;
      return this;
    },
    json(obj) {
      this.body = obj;
      this.ended = true;
      return this;
    },
    send(payload) {
      this.body = payload;
      this.ended = true;
      return this;
    },
    end() {
      this.ended = true;
      return this;
    },
  };
}

async function call(method, query, { upstream } = {}) {
  const savedEnv = { ...process.env };
  const calls = [];
  Object.assign(process.env, {
    PB_PROXY_URL: 'https://proxy.example.test',
    PB_PROXY_KEY: 'test-key',
  });
  globalThis.fetch = async (target, opts) => {
    calls.push({ target, opts });
    if (upstream) return upstream();
    return new Response(JSON.stringify({ items: [], totalItems: 0 }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  };
  try {
    const res = makeRes();
    await handler(makeReq(method, query), res);
    return { res, calls };
  } finally {
    globalThis.fetch = undefined;
    for (const key of Object.keys(process.env)) {
      if (!(key in savedEnv)) delete process.env[key];
    }
    Object.assign(process.env, savedEnv);
  }
}

test('OPTIONS advertises the read-only method set', async () => {
  const { res, calls } = await call('OPTIONS', {});
  assert.equal(res.statusCode, 204);
  assert.equal(res.headers.allow, 'GET, HEAD, OPTIONS');
  assert.equal(calls.length, 0);
});

test('POST is refused before any upstream fetch', async () => {
  const { res, calls } = await call('POST', { collection: 'alerts' });
  assert.equal(res.statusCode, 405);
  assert.equal(calls.length, 0);
});

test('unknown collection is refused before any upstream fetch', async () => {
  const { res, calls } = await call('GET', { collection: 'admins' });
  assert.equal(res.statusCode, 400);
  assert.equal(calls.length, 0);
});

test('missing collection is refused', async () => {
  const { res, calls } = await call('GET', {});
  assert.equal(res.statusCode, 400);
  assert.equal(calls.length, 0);
});

test('allowlisted filter is forwarded and the key stays upstream', async () => {
  const { res, calls } = await call('GET', {
    collection: 'alerts',
    filter: "severity~'warning'&&resolved=false",
    sort: '-timestamp',
    perPage: '50',
  });
  assert.equal(res.statusCode, 200);
  assert.equal(calls.length, 1);
  const url = new URL(calls[0].target);
  assert.equal(url.pathname, '/api/collections/alerts/records');
  assert.equal(url.searchParams.get('filter'), "severity~'warning'&&resolved=false");
  assert.equal(url.searchParams.get('sort'), '-timestamp');
  assert.equal(url.searchParams.get('perPage'), '50');
  assert.equal(calls[0].opts.headers['X-PigPulse-Key'], 'test-key');
  assert.equal(res.headers['content-type'], 'application/json; charset=utf-8');
  assert.equal(res.headers['x-content-type-options'], 'nosniff');
});

test('filter with unsupported characters is refused', async () => {
  const { res, calls } = await call('GET', {
    collection: 'alerts',
    filter: "severity='warning'||id!='';rm -rf /",
  });
  assert.equal(res.statusCode, 400);
  assert.equal(calls.length, 0);
});

test('perPage is strictly parsed and clamped to the proxy cap', async () => {
  let out = await call('GET', { collection: 'alerts', perPage: '1000' });
  assert.equal(new URL(out.calls[0].target).searchParams.get('perPage'), '100');

  out = await call('GET', { collection: 'alerts', perPage: '50abc' });
  assert.equal(out.res.statusCode, 400);
  assert.equal(out.calls.length, 0);
});

test('unknown query parameters are not passed through', async () => {
  const { calls } = await call('GET', { collection: 'alerts', evil: '1', filter: "severity='INFO'" });
  const url = new URL(calls[0].target);
  assert.equal(url.searchParams.get('evil'), null);
  assert.equal(url.searchParams.get('filter'), "severity='INFO'");
});

test('upstream 429 is forwarded with Retry-After, not hidden as 502', async () => {
  const { res } = await call(
    'GET',
    { collection: 'alerts' },
    { upstream: () => new Response('slow down', { status: 429, headers: { 'retry-after': '30' } }) },
  );
  assert.equal(res.statusCode, 429);
  assert.equal(res.headers['retry-after'], '30');
});

test('other upstream failures stay a labelled 502', async () => {
  const { res } = await call(
    'GET',
    { collection: 'alerts' },
    { upstream: () => new Response('boom', { status: 500 }) },
  );
  assert.equal(res.statusCode, 502);
  assert.deepEqual(res.body, { error: 'upstream returned 500' });
});
