/**
 * PigPulse v3 — PocketBase record update helper.
 *
 * Extends the existing zero-dep PB client with PATCH support for updating
 * individual records (e.g. marking alerts as resolved).
 */

import { Platform } from 'react-native';
import { resolveBaseUrls } from './pocketbase';

function requireBase(context: string): string {
  const base = resolveBaseUrls()[0];
  if (base === undefined) {
    throw new Error(`${context} failed: no selected PocketBase source`);
  }
  return base;
}

/**
 * Update a PocketBase record via PATCH.
 *
 * Open collections (updateRule="") need no auth; privileged ones require a
 * token. The alerts collection has updateRule="" so this works without auth
 * for the acknowledge workflow.
 */
export async function pbUpdate<T = Record<string, unknown>>(
  collection: string,
  id: string,
  data: Record<string, unknown>,
  token?: string | null,
): Promise<T> {
  if (Platform.OS === 'web') {
    // The deployed web app only has the READ-ONLY telemetry bridge: there is no
    // write path, and the old `_method=PATCH` URL always answered 405. Fail
    // with the real reason instead of a misleading network error.
    throw new Error(
      'Updating records is not available on the web build (read-only bridge). Use the PigPulse mobile app.',
    );
  }
  const base = requireBase(`pbUpdate ${collection}`);
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const url = `${base}/api/collections/${collection}/records/${id}`;
  const res = await fetch(url, {
    method: 'PATCH',
    headers,
    body: JSON.stringify(data),
  });
  if (!res.ok) throw new Error(`pbUpdate ${collection} ${res.status}: ${await res.text()}`);
  return (await res.json()) as T;
}
