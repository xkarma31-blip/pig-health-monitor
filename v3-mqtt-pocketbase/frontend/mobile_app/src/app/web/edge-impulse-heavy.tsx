import { Redirect } from 'expo-router';

/**
 * Retired mock training/deploy screen. Forward direct links to Analytics,
 * which shows the real cough-classifier status.
 */
export default function EdgeImpulseHeavyRedirect() {
  return <Redirect href="/web/analytics" />;
}
