/**
 * PigPulse v3 — unified auth hook (PocketBase, self-hosted; NO Firebase)
 *
 * API kept identical to the deployed v2 hook:
 *   const { user, loading, logout } = useAuth();
 *
 * user.admin === true  → admin role (technician dashboard /web/*)
 * user.admin === false → end-user role (live herd data + enrollment)
 * user === null        → signed out (guest mode: live reads, no writes)
 */

import { useState, useEffect, useCallback } from 'react';
import {
  getAuthUser,
  initPBAuth,
  logout as pbLogout,
  subscribeAuth,
  type PBAuthUser,
} from '../utils/pocketbase-auth';

export function useAuth() {
  const [user, setUser] = useState<PBAuthUser>(getAuthUser());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    (async () => {
      await initPBAuth(); // rehydrate from localStorage (web) / AsyncStorage (native)
      if (!alive) return;
      setUser(getAuthUser());
      setLoading(false);
    })();

    // Subscribe to auth changes (login/logout/cross-tab sync) — no polling.
    const unsubscribe = subscribeAuth(() => setUser(getAuthUser()));
    return () => {
      alive = false;
      unsubscribe();
    };
  }, []);

  const doLogout = useCallback(async () => {
    await pbLogout();
    setUser(null);
  }, []);

  return { user, loading, logout: doLogout };
}