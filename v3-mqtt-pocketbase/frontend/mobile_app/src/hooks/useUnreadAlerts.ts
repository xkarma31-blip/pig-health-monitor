import { useEffect, useState } from 'react';
import { pbList } from '../utils/pocketbase';
import { subscribeAlerts } from '../utils/pocketbase-data';

/**
 * Number of unresolved alerts, used for the Alerts nav badge.
 *
 * The live subscription only carries the newest page, so counting inside it
 * would cap the badge at the page size (it once read "50" for tens of
 * thousands). Realtime events only TRIGGER an exact `resolved=false` count.
 * Failures keep the last known badge rather than flashing 0.
 */
export function useUnreadAlerts(): number {
  const [count, setCount] = useState(0);

  useEffect(() => {
    let alive = true;
    const refresh = () => {
      pbList('alerts', { filter: 'resolved=false', perPage: 1 })
        .then((result) => {
          if (alive) setCount(result.totalItems);
        })
        .catch(() => {
          /* offline/error: keep the last known count */
        });
    };
    const unsub = subscribeAlerts(() => refresh(), () => {});
    refresh();
    return () => {
      alive = false;
      unsub();
    };
  }, []);

  return count;
}
