import { Redirect } from 'expo-router';

/**
 * Retired mock Edge Impulse screen. Analytics hosts the real
 * CoughClassifierCard backed by the Pi cough status endpoint.
 */
export default function EdgeImpulseWebRedirect() {
  return <Redirect href="/web/analytics" />;
}
