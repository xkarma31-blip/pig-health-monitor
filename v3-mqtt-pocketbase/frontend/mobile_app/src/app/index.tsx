import React, { useEffect, useState } from 'react';
import { Redirect } from 'expo-router';
import { hasSeenWelcome } from '../utils/welcomeStore';

/**
 * First launch → the opening page; every launch after that → straight to Home.
 * Renders nothing for the instant it takes to read the flag.
 */
export default function RootIndex() {
  const [target, setTarget] = useState<'/welcome' | '/tabs' | null>(null);

  useEffect(() => {
    let alive = true;
    void hasSeenWelcome().then((seen) => {
      if (alive) setTarget(seen ? '/tabs' : '/welcome');
    });
    return () => {
      alive = false;
    };
  }, []);

  if (!target) return null;
  return <Redirect href={target} />;
}
