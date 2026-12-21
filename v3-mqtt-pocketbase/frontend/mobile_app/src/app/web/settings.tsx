import { Redirect } from 'expo-router';

/** Legacy admin settings page; the real settings screen owns theme, sound, nodes, and version. */
export default function WebSettingsRedirect() {
  return <Redirect href="/tabs/settings" />;
}
