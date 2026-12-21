import { Redirect } from 'expo-router';

/** Legacy admin feed page; forward to the real live thermal section. */
export default function WebFeedRedirect() {
  return <Redirect href="/tabs/history?section=live" />;
}
