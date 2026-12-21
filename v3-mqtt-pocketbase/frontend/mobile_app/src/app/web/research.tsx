import { Redirect } from 'expo-router';

/** Legacy mock research page (placeholder papers); forward to real Analytics. */
export default function WebResearchRedirect() {
  return <Redirect href="/web/analytics" />;
}
