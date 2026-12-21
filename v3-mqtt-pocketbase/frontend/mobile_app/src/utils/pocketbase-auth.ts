/**
 * PigPulse v3 — PocketBase auth (self-hosted, NO Firebase)
 *
 * Two roles (both read the same live MQTT→PocketBase data):
 *   - admin    → signs in via /api/admins/auth-with-password; technician
 *                dashboard (/web/*: devices, alerts, analytics, roster review)
 *   - end-user → signs in via /api/collections/users/auth-with-password;
 *                mobile tabs + herd enrollment (owns created pig records)
 *
 * Auth state is shared through module-level listeners (`subscribeAuth`) so
 * hooks/screens update immediately on login/logout and across browser tabs.
 */

import { Platform } from 'react-native';
import { useState, useEffect } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { resolveBaseUrls } from './pocketbase';

export type PBAuthUser = {
  id: string;
  email: string;
  name?: string;
  displayName?: string;
  admin: boolean;
  token: string;
  raw: Record<string, unknown>;
} | null;

const STORAGE_KEY = 'pigpulse.pb.auth';

let currentUser: PBAuthUser = null;
const listeners: Set<() => void> = new Set();

function notify() {
  listeners.forEach((l) => l());
}

/** Subscribe to auth state changes (login, logout, rehydrate, cross-tab sync). */
export function subscribeAuth(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function persist(user: PBAuthUser) {
  currentUser = user;
  if (Platform.OS === 'web' && typeof localStorage !== 'undefined') {
    if (user) localStorage.setItem(STORAGE_KEY, JSON.stringify(user));
    else localStorage.removeItem(STORAGE_KEY);
  } else {
    // Native: persist across app restarts (AsyncStorage). Fire-and-forget.
    try {
      if (user) AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(user));
      else AsyncStorage.removeItem(STORAGE_KEY);
    } catch {
      /* fire-and-forget: losing a cached session is never fatal */
    }
  }
  notify();
}

/** Rehydrate the session from web localStorage / native AsyncStorage. */
export async function initPBAuth(): Promise<void> {
  try {
    let raw: string | null = null;
    if (Platform.OS === 'web' && typeof localStorage !== 'undefined') {
      raw = localStorage.getItem(STORAGE_KEY);
    } else {
      raw = await AsyncStorage.getItem(STORAGE_KEY);
    }
    if (raw) {
      const u = JSON.parse(raw) as PBAuthUser;
      if (u && u.token) {
        currentUser = u;
        notify();
      }
    }
  } catch {
    /* no cached session — cold start, signed out */
  }
}

async function authRequest(endpoint: string, body: Record<string, unknown>): Promise<PBAuthUser> {
  // Same resolution order as the data client: the farmer-saved setup address
  // outranks build-time env vars. Web resolves to same-origin ('').
  const urls = resolveBaseUrls();
  let lastErr = '';
  for (const base of urls) {
    try {
      const res = await fetch(`${base}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const raw = await res.text();
        let detail = '';
        try {
          const body = JSON.parse(raw) as { message?: string };
          detail = typeof body.message === 'string' ? body.message : '';
        } catch {
          /* HTML/plain error page — never show it to the user */
        }
        throw new Error(detail || `Sign-in failed (HTTP ${res.status})`);
      }
      const data = (await res.json()) as {
        token: string;
        record?: Record<string, unknown>;
        admin?: Record<string, unknown>;
      };
      const isAdmin = Boolean(data.admin);
      const rec = (isAdmin ? data.admin : data.record) || {};
      const user: PBAuthUser = {
        id: String(rec.id || rec.email || ''),
        email: String(rec.email || body.identity || ''),
        name: rec.name ? String(rec.name) : undefined,
        admin: isAdmin,
        token: data.token,
        raw: rec,
      };
      persist(user);
      return user;
    } catch (e: unknown) {
      lastErr = e instanceof Error ? String(e.message || e) : String(e);
      // A server that answered with an auth error will reject every fallback
      // the same way — surface it. Only transport-level failures justify
      // trying the next base.
      if (
        lastErr.includes('Failed to fetch') ||
        lastErr.includes('Network') ||
        lastErr.includes('Load failed') ||
        lastErr.includes('Invalid URL') ||
        lastErr.includes('timeout') ||
        lastErr.toLowerCase().includes('timed out')
      ) continue;
      throw e;
    }
  }
  throw new Error(lastErr || 'PB auth failed on all URLs');
}

/** End-user sign-in (live herd data role). */
export async function loginWithEmail(email: string, password: string): Promise<PBAuthUser> {
  return authRequest('/api/collections/users/auth-with-password', {
    identity: email.trim(),
    password,
  });
}

/** Admin sign-in (technician dashboard role). */
export async function loginAdmin(identity: string, password: string): Promise<PBAuthUser> {
  return authRequest('/api/admins/auth-with-password', {
    identity: identity.trim(),
    password,
  });
}

export async function logout(): Promise<void> {
  persist(null);
}

export const setAuthUser = async (user: PBAuthUser) => {
  persist(user);
};

export const getAuthUser = () => currentUser;

// Cross-tab sync on web: adopt the session another tab wrote WITHOUT writing
// back (writing here would bounce storage events between tabs forever).
function syncFromStorage() {
  if (Platform.OS !== 'web' || typeof localStorage === 'undefined') return;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const next = raw ? (JSON.parse(raw) as PBAuthUser) : null;
    const same =
      (next?.id ?? null) === (currentUser?.id ?? null) &&
      (next?.token ?? null) === (currentUser?.token ?? null);
    if (!same) {
      currentUser = next;
      notify();
    }
  } catch {
    /* ignore malformed cross-tab payloads */
  }
}
if (Platform.OS === 'web' && typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('storage', (event: StorageEvent) => {
    if (event.key === STORAGE_KEY || event.key === null) syncFromStorage();
  });
}

/** React hook — returns user (or null). Matches utils/auth.ts shape. */
export function useAuth() {
  const [user, setUser] = useState<PBAuthUser>(currentUser);
  useEffect(() => {
    const listener = () => setUser(currentUser);
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  }, []);
  return user;
}