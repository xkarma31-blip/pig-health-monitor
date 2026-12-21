import { Redirect } from 'expo-router';

/** Legacy mock metrics page; Analytics renders the real PocketBase-backed charts. */
export default function WebMetricsRedirect() {
  return <Redirect href="/web/analytics" />;
}
