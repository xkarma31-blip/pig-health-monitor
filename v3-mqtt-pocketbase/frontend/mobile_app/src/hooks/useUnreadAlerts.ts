import { useEffect, useState } from 'react';
import { subscribeAlerts } from '../utils/pocketbase-data';

/**
 * Number of unresolved alerts, used for the Alerts nav badge.
 * Reads the live alerts subscription; failures silently keep the last count.
 */
export function useUnreadAlerts(): number {
  const [count, setCount] = useState(0);

  useEffect(() => {
    let alive = true;
    const unsub = subscribeAlerts(
      (records) => {
        if (!alive) return;
        setCount(records.filter((r) => !r.resolved).length);
      },
      () => {
        /* offline/error: keep last known badge rather than flashing 0 */
      },
    );
    return () => {
      alive = false;
      unsub();
    };
  }, []);

  return count;
}
