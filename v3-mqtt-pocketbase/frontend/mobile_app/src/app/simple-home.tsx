import { Redirect } from 'expo-router';

/**
 * Legacy dev landing page. Kept as a route so old links do not 404, but it
 * sends visitors to the real home screen instead of showing stale claims.
 */
export default function SimpleHomeScreen() {
  return <Redirect href="/" />;
}
