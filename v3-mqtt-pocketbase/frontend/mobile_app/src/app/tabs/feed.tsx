import { Redirect } from 'expo-router';
import { LEGACY_LIVE_REDIRECT_HREF } from '../../utils/history-navigation';

/**
 * Retired legacy feed tab route. Redirects to the live section of the History
 * tab instead of rendering the old hardcoded feed.
 */
export default function LegacyFeedTabRedirect() {
  return <Redirect href={LEGACY_LIVE_REDIRECT_HREF} />;
}
